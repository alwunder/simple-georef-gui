"""Helpers for building and publishing ArcGIS Online raster tile layers."""

import os
import re
import time
from urllib.parse import quote


WEB_MERCATOR_WKID = 3857

# ArcGIS Online / Bing Maps / Google Maps cache scale denominators, levels 0-23.
ARCGIS_ONLINE_SCALES = (
    591657527.591555,
    295828763.795777,
    147914381.897889,
    73957190.948944,
    36978595.474472,
    18489297.737236,
    9244648.868618,
    4622324.434309,
    2311162.217155,
    1155581.108577,
    577790.554289,
    288895.277144,
    144447.638572,
    72223.819286,
    36111.909643,
    18055.954822,
    9027.977411,
    4513.988705,
    2256.994353,
    1128.497176,
    564.248588,
    282.124294,
    141.062147,
    70.5310735,
)

TILE_JOB_TERMINAL_STATUSES = {
    "CANCELED",
    "CANCELLED",
    "COMPLETED",
    "DONE",
    "ERROR",
    "FAILED",
    "PARTIALERROR",
    "SUCCEEDED",
    "SUCCESS",
    "TIMEDOUT",
}
TILE_JOB_FAILED_STATUSES = {
    "CANCELED",
    "CANCELLED",
    "ERROR",
    "FAILED",
    "PARTIALERROR",
    "TIMEDOUT",
}


class TileCacheBusyError(RuntimeError):
    """Report that ArcGIS Online has active cache work for a tile service."""


def normalize_service_name(value):
    """Return an ArcGIS service-safe name containing letters, digits, and underscores."""
    normalized = re.sub(r"[^A-Za-z0-9_]+", "_", str(value or "").strip())
    normalized = re.sub(r"_+", "_", normalized).strip("_")
    if normalized and normalized[0].isdigit():
        normalized = f"layer_{normalized}"
    return normalized


def parse_tags(value):
    """Return a de-duplicated list of non-empty comma-separated ArcGIS item tags."""
    tags = []
    seen = set()
    for raw_tag in str(value or "").split(","):
        tag = raw_tag.strip()
        normalized = tag.casefold()
        if tag and normalized not in seen:
            tags.append(tag)
            seen.add(normalized)
    return tags


def validate_publish_options(options):
    """Validate and normalize tile publishing options supplied by the UI."""
    normalized = dict(options or {})
    title = str(normalized.get("title") or "").strip()
    service_name = normalize_service_name(normalized.get("service_name"))
    tags = parse_tags(normalized.get("tags"))

    if not title:
        raise ValueError("Layer title is required.")
    if not service_name:
        raise ValueError("Service name is required.")
    if not tags:
        raise ValueError("Provide at least one tag.")

    try:
        min_level = int(normalized.get("min_level"))
        max_level = int(normalized.get("max_level"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Minimum and maximum levels of detail must be whole numbers.") from exc

    highest_level = len(ARCGIS_ONLINE_SCALES) - 1
    if min_level < 0 or max_level > highest_level:
        raise ValueError(f"Levels of detail must be between 0 and {highest_level}.")
    if min_level > max_level:
        raise ValueError("Minimum level of detail cannot exceed the maximum level.")

    resampling = str(normalized.get("resampling") or "BILINEAR").strip().upper()
    if resampling not in {"NEAREST", "BILINEAR", "CUBIC"}:
        raise ValueError("Resampling must be Nearest, Bilinear, or Cubic.")

    operation_mode = str(normalized.get("operation_mode") or "publish_new").strip().lower()
    if operation_mode not in {"publish_new", "replace_existing"}:
        raise ValueError("Publishing mode must create a new layer or replace an existing layer.")

    replace_target_id = str(normalized.get("replace_target_id") or "").strip()
    archive_service_name = normalize_service_name(normalized.get("archive_service_name"))
    if operation_mode == "replace_existing":
        if not replace_target_id:
            raise ValueError("Choose an existing hosted tile layer to replace.")
        if not archive_service_name:
            raise ValueError("Archive service name is required when replacing a layer.")
        if archive_service_name.casefold() == service_name.casefold():
            raise ValueError("Archive and update service names must be different.")

    group_ids = list(normalized.get("group_ids") or [])
    share_org = bool(normalized.get("share_org"))
    share_everyone = bool(normalized.get("share_everyone"))
    if operation_mode == "replace_existing":
        group_ids = []
        share_org = False
        share_everyone = False

    normalized.update(
        {
            "title": title,
            "service_name": service_name,
            "tags": tags,
            "min_level": min_level,
            "max_level": max_level,
            "resampling": resampling,
            "description": str(normalized.get("description") or "").strip(),
            "snippet": str(normalized.get("snippet") or "").strip(),
            "folder_id": str(normalized.get("folder_id") or "").strip(),
            "group_ids": group_ids,
            "share_org": share_org,
            "share_everyone": share_everyone,
            "delete_source_package": bool(normalized.get("delete_source_package")),
            "operation_mode": operation_mode,
            "replace_target_id": replace_target_id,
            "replace_target_title": str(normalized.get("replace_target_title") or "").strip(),
            "archive_service_name": archive_service_name,
            "replace_item_info": bool(normalized.get("replace_item_info")),
        }
    )
    return normalized


def build_web_mercator_tile_package(
    arcpy_module,
    source_geotiff,
    workspace,
    package_stem,
    min_level,
    max_level,
    resampling="BILINEAR",
    status_callback=None,
    gdal_module=None,
):
    """Project a GeoTIFF and build an ArcGIS Online-scheme TPKX tile package."""

    def report(message):
        if status_callback is not None:
            status_callback(message)

    package_stem = normalize_service_name(package_stem)
    if not package_stem:
        raise ValueError("A valid package name is required.")
    if not 0 <= int(min_level) <= int(max_level) < len(ARCGIS_ONLINE_SCALES):
        raise ValueError("Invalid ArcGIS Online level-of-detail range.")

    os.makedirs(workspace, exist_ok=True)
    cache_folder = os.path.join(workspace, "cache")
    os.makedirs(cache_folder, exist_ok=True)
    projected_rgba_raster = os.path.join(workspace, "web_mercator_rgba.tif")
    projected_raster = os.path.join(workspace, "web_mercator.tif")
    package_path = os.path.join(workspace, f"{package_stem}.tpkx")
    cache_name = f"{package_stem}_cache"

    target_spatial_reference = arcpy_module.SpatialReference(WEB_MERCATOR_WKID)
    source_description = arcpy_module.Describe(source_geotiff)
    source_spatial_reference = getattr(source_description, "spatialReference", None)
    geographic_transformation = None
    if source_spatial_reference is not None:
        try:
            transformations = arcpy_module.ListTransformations(
                source_spatial_reference,
                target_spatial_reference,
                getattr(source_description, "extent", None),
            )
        except Exception:
            transformations = []
        if transformations:
            geographic_transformation = transformations[0]

    report("Reprojecting the georeferenced image to Web Mercator (EPSG:3857)...")
    arcpy_module.management.ProjectRaster(
        source_geotiff,
        projected_rgba_raster,
        target_spatial_reference,
        resampling,
        geographic_transform=geographic_transformation,
    )

    report("Converting the reprojection edge mask to transparent NoData...")
    _create_masked_rgb_geotiff(
        projected_rgba_raster,
        projected_raster,
        gdal_module=gdal_module,
    )

    report(
        "Building local tiles with the ArcGIS Online / Bing Maps / Google Maps "
        f"scheme (levels {min_level}-{max_level})..."
    )
    cache_result = arcpy_module.management.ManageTileCache(
        cache_folder,
        "RECREATE_ALL_TILES",
        cache_name,
        projected_raster,
        "ARCGISONLINE_SCHEME",
        min_cached_scale=str(ARCGIS_ONLINE_SCALES[int(min_level)]),
        max_cached_scale=str(ARCGIS_ONLINE_SCALES[int(max_level)]),
        ready_to_serve_format="NON_READY_TO_SERVE_FORMAT",
    )
    try:
        cache_source = cache_result.getOutput(0)
    except Exception:
        cache_source = os.path.join(cache_folder, cache_name)

    report("Packaging the local tile cache as TPKX...")
    export_result = arcpy_module.management.ExportTileCache(
        cache_source,
        workspace,
        os.path.basename(package_path),
        "TILE_PACKAGE_TPKX",
        "COMPACT_V2",
    )
    try:
        exported_path = str(export_result.getOutput(0) or package_path)
    except Exception:
        exported_path = package_path
    if not os.path.exists(exported_path) and os.path.exists(package_path):
        exported_path = package_path
    if not os.path.exists(exported_path):
        raise RuntimeError("ArcPy completed without creating the expected TPKX file.")
    return exported_path


def _create_masked_rgb_geotiff(source_raster, output_raster, gdal_module=None):
    """Convert an RGBA GeoTIFF alpha band to an internal raster validity mask."""
    if gdal_module is None:
        try:
            from osgeo import gdal as gdal_module
        except Exception as exc:
            raise RuntimeError(
                "GDAL (osgeo) is required to preserve transparent reprojection edges."
            ) from exc

    use_exceptions = getattr(gdal_module, "UseExceptions", None)
    if callable(use_exceptions):
        use_exceptions()

    source_dataset = gdal_module.Open(source_raster)
    if source_dataset is None:
        raise RuntimeError("GDAL could not open the projected raster.")
    raster_count = int(getattr(source_dataset, "RasterCount", 0) or 0)
    source_dataset = None
    if raster_count < 4:
        raise RuntimeError(
            "The projected raster does not contain the alpha band needed "
            "to mask reprojection edges."
        )

    get_config = getattr(gdal_module, "GetConfigOption", None)
    previous_mask_setting = get_config("GDAL_TIFF_INTERNAL_MASK") if callable(get_config) else None
    gdal_module.SetConfigOption("GDAL_TIFF_INTERNAL_MASK", "YES")
    try:
        translate_options = gdal_module.TranslateOptions(
            format="GTiff",
            bandList=[1, 2, 3],
            maskBand=4,
            creationOptions=["COMPRESS=LZW", "TILED=YES", "BIGTIFF=IF_SAFER"],
        )
        output_dataset = gdal_module.Translate(
            output_raster,
            source_raster,
            options=translate_options,
        )
        if output_dataset is None:
            raise RuntimeError("GDAL did not create the masked Web Mercator raster.")
        flush_cache = getattr(output_dataset, "FlushCache", None)
        if callable(flush_cache):
            flush_cache()
        output_dataset = None
    finally:
        gdal_module.SetConfigOption("GDAL_TIFF_INTERNAL_MASK", previous_mask_setting)

    if not os.path.exists(output_raster):
        raise RuntimeError("GDAL completed without creating the masked Web Mercator raster.")
    return output_raster


def add_tile_package(gis, package_path, options):
    """Add a tile package item to the selected folder, supporting old and new APIs."""
    item_properties = {
        "title": options["title"],
        "type": "Tile Package",
        "tags": options["tags"],
        "description": options.get("description", ""),
        "snippet": options.get("snippet", ""),
    }
    folder_id = options.get("folder_id") or None
    folders_manager = getattr(gis.content, "folders", None)
    if folders_manager is not None:
        folder = folders_manager.get(folder=folder_id)
        if folder is None:
            raise ValueError("The selected ArcGIS Online content folder is no longer available.")
        add_job = folder.add(item_properties=item_properties, file=package_path)
        return add_job.result() if hasattr(add_job, "result") else add_job

    return gis.content.add(
        item_properties=item_properties,
        data=package_path,
        folder=folder_id,
    )


def publish_tile_package(package_item, options):
    """Publish an uploaded tile package item as a hosted tile layer."""
    publish_parameters = {
        "name": options["service_name"],
        "description": options.get("description", ""),
    }
    return package_item.publish(
        publish_parameters=publish_parameters,
        file_type="tilePackage",
        build_initial_cache=True,
    )


def is_owned_hosted_tile_layer(item, username):
    """Return whether an item is an owned ArcGIS hosted raster tile service."""
    if item is None:
        return False
    item_type = str(getattr(item, "type", "") or "").strip().casefold()
    owner = str(getattr(item, "owner", "") or "").strip().casefold()
    item_url = str(getattr(item, "url", "") or "").strip().rstrip("/").casefold()
    raw_type_keywords = getattr(item, "typeKeywords", None) or []
    if isinstance(raw_type_keywords, str):
        raw_type_keywords = raw_type_keywords.split(",")
    type_keywords = {
        str(keyword or "").strip().casefold()
        for keyword in raw_type_keywords
    }
    return (
        item_type == "map service"
        and owner == str(username or "").strip().casefold()
        and item_url.endswith("/mapserver")
        and "hosted service" in type_keywords
    )


def validate_arcgis_online_tiling_scheme(gis, item):
    """Validate that a hosted tile item uses the ArcGIS Online cache grid."""
    item_url = str(getattr(item, "url", "") or "").strip()
    if not item_url:
        raise ValueError("The selected tile layer does not have a service URL.")

    related_items = getattr(item, "related_items", None)
    if callable(related_items):
        try:
            source_services = list(related_items("Service2Service", "reverse") or [])
        except Exception:
            source_services = []
        if any(
            str(getattr(source, "type", "") or "").strip().casefold()
            == "feature service"
            for source in source_services
        ):
            raise ValueError(
                "The selected tile layer is associated with a hosted feature layer "
                "and cannot be replaced."
            )

    session = getattr(gis, "session", None)
    if session is not None and hasattr(session, "get"):
        response = session.get(item_url, params={"f": "json"})
        raise_for_status = getattr(response, "raise_for_status", None)
        if callable(raise_for_status):
            raise_for_status()
        properties = response.json()
    else:
        connection = getattr(gis, "_con", None)
        if connection is None:
            raise RuntimeError("The ArcGIS Online session cannot inspect the target layer.")
        properties = connection.get(item_url, {"f": "json"})

    if not isinstance(properties, dict):
        raise ValueError("ArcGIS Online returned invalid target-layer properties.")
    if isinstance(properties.get("error"), dict):
        raise ValueError(
            str(properties["error"].get("message") or "The target layer could not be inspected.")
        )
    if properties.get("singleFusedMapCache") is not True:
        raise ValueError("The selected target is not a cached raster tile layer.")

    tile_info = properties.get("tileInfo")
    if not isinstance(tile_info, dict):
        raise ValueError("The selected target does not expose a tiling scheme.")
    spatial_reference = tile_info.get("spatialReference") or {}
    wkids = {
        int(value)
        for value in (
            spatial_reference.get("wkid"),
            spatial_reference.get("latestWkid"),
        )
        if str(value or "").isdigit()
    }
    if not wkids.intersection({3857, 102100, 102113}):
        raise ValueError("The target tiling scheme is not Web Mercator.")
    if int(tile_info.get("rows") or 0) != 256 or int(tile_info.get("cols") or 0) != 256:
        raise ValueError("The target tiling scheme does not use 256-pixel tiles.")

    origin = tile_info.get("origin") or {}
    try:
        origin_x = float(origin.get("x"))
        origin_y = float(origin.get("y"))
    except (TypeError, ValueError) as exc:
        raise ValueError("The target tiling scheme does not define a valid origin.") from exc
    if abs(origin_x + 20037508.342787) > 0.01 or abs(origin_y - 20037508.342787) > 0.01:
        raise ValueError("The target does not use the ArcGIS Online tile origin.")

    matched_levels = 0
    for lod in tile_info.get("lods") or []:
        try:
            level = int(lod.get("level"))
            scale = float(lod.get("scale"))
        except (AttributeError, TypeError, ValueError):
            continue
        if not 0 <= level < len(ARCGIS_ONLINE_SCALES):
            continue
        expected_scale = ARCGIS_ONLINE_SCALES[level]
        if abs(scale - expected_scale) / expected_scale > 1e-8:
            raise ValueError(
                f"The target's level {level} scale does not match the ArcGIS Online scheme."
            )
        matched_levels += 1
    if not matched_levels:
        raise ValueError("The target does not expose ArcGIS Online levels of detail.")
    return True


def _tile_service_admin_url(item):
    """Return the ArcGIS Online administration URL for a hosted tile service."""
    item_url = str(getattr(item, "url", "") or "").strip().rstrip("/")
    if not item_url:
        raise ValueError("The tile layer does not have a service URL.")
    lowered_url = item_url.casefold()
    public_marker = "/rest/services/"
    admin_marker = "/rest/admin/services/"
    if admin_marker in lowered_url:
        return item_url
    marker_index = lowered_url.find(public_marker)
    if marker_index < 0:
        raise ValueError("The tile layer does not expose an ArcGIS service URL.")
    return (
        item_url[:marker_index]
        + admin_marker
        + item_url[marker_index + len(public_marker):]
    )


def get_tile_cache_jobs(gis, item):
    """Return normalized cache-job summaries for an ArcGIS Online tile layer."""
    jobs_url = f"{_tile_service_admin_url(item)}/jobs"
    session = getattr(gis, "session", None)
    if session is not None and hasattr(session, "get"):
        response = session.get(jobs_url, params={"f": "json"})
        raise_for_status = getattr(response, "raise_for_status", None)
        if callable(raise_for_status):
            raise_for_status()
        response_data = response.json()
    else:
        connection = getattr(gis, "_con", None)
        if connection is None:
            raise RuntimeError("The ArcGIS Online session cannot inspect tile cache jobs.")
        response_data = connection.get(jobs_url, {"f": "json"})

    if not isinstance(response_data, dict):
        raise RuntimeError("ArcGIS Online returned an invalid tile cache job response.")
    error = response_data.get("error")
    if isinstance(error, dict):
        message = str(error.get("message") or "ArcGIS Online could not inspect cache jobs.")
        details = [str(value) for value in (error.get("details") or []) if value]
        if details:
            message += " " + " ".join(details)
        raise RuntimeError(message)

    normalized_jobs = []
    for raw_job in response_data.get("jobs") or []:
        if not isinstance(raw_job, dict):
            continue
        job_id = str(raw_job.get("id") or raw_job.get("jobId") or "").strip()
        status = str(raw_job.get("status") or raw_job.get("jobStatus") or "").strip()
        try:
            percent_complete = int(raw_job.get("percentComplete"))
        except (TypeError, ValueError):
            percent_complete = None
        normalized_jobs.append(
            {
                "id": job_id,
                "status": status,
                "normalized_status": re.sub(r"[^A-Za-z]", "", status).upper(),
                "type": str(raw_job.get("type") or "").strip(),
                "percent_complete": percent_complete,
            }
        )
    return normalized_jobs


def get_active_tile_cache_jobs(gis, item):
    """Return cache jobs that ArcGIS Online has not reported as terminal."""
    return [
        job
        for job in get_tile_cache_jobs(gis, item)
        if job["normalized_status"] not in TILE_JOB_TERMINAL_STATUSES
    ]


def wait_for_tile_cache_idle(
    gis,
    item,
    timeout_seconds=1800,
    poll_interval_seconds=5,
    status_callback=None,
    fail_on_latest_error=False,
):
    """Wait for a hosted tile service's cache jobs to reach terminal states."""
    deadline = time.monotonic() + max(0, float(timeout_seconds))
    observed_job_ids = set()
    while True:
        jobs = get_tile_cache_jobs(gis, item)
        active_jobs = [
            job
            for job in jobs
            if job["normalized_status"] not in TILE_JOB_TERMINAL_STATUSES
        ]
        observed_job_ids.update(job["id"] for job in active_jobs if job["id"])
        failed_jobs = [
            job
            for job in jobs
            if job["normalized_status"] in TILE_JOB_FAILED_STATUSES
            and (
                job["id"] in observed_job_ids
                or (fail_on_latest_error and job is jobs[-1])
            )
        ]
        if failed_jobs:
            failed_status = failed_jobs[-1]["status"] or "failed"
            raise RuntimeError(
                f"ArcGIS Online tile cache job {failed_jobs[-1]['id'] or ''} "
                f"finished with status {failed_status}.".replace("job  finished", "job finished")
            )
        if not active_jobs:
            return jobs
        if time.monotonic() >= deadline:
            statuses = ", ".join(
                job["status"] or job["id"] or "unknown"
                for job in active_jobs
            )
            raise TileCacheBusyError(
                "ArcGIS Online is still processing tile cache work "
                f"after {int(timeout_seconds)} seconds ({statuses})."
            )
        if status_callback is not None:
            percentages = [
                job["percent_complete"]
                for job in active_jobs
                if job["percent_complete"] is not None
            ]
            progress_note = f" ({max(percentages)}%)" if percentages else ""
            status_callback(
                f"Waiting for ArcGIS Online tile cache processing{progress_note}..."
            )
        time.sleep(max(0.1, float(poll_interval_seconds)))


def replace_tile_layer(gis, target_item, update_item, archive_service_name, replace_item_info=False):
    """Replace a hosted tile layer through the authenticated portal session."""
    target_item_id = str(getattr(target_item, "id", target_item) or "").strip()
    update_item_id = str(getattr(update_item, "id", update_item) or "").strip()
    archive_service_name = normalize_service_name(archive_service_name)
    if not target_item_id or not update_item_id:
        raise ValueError("Target and update tile layer item IDs are required.")
    if target_item_id == update_item_id:
        raise ValueError("Target and update tile layers must be different items.")
    if not archive_service_name:
        raise ValueError("A valid archive service name is required.")

    user = gis.users.me
    username = str(getattr(user, "username", "") or "").strip()
    portal_url = str(getattr(gis, "url", "") or "").rstrip("/")
    if not username or not portal_url:
        raise RuntimeError("The ArcGIS Online session does not identify its portal user.")

    if portal_url.casefold().endswith("/sharing/rest"):
        sharing_root = portal_url
    else:
        sharing_root = f"{portal_url}/sharing/rest"
    endpoint = (
        f"{sharing_root}/content/users/{quote(username, safe='')}/replaceService"
    )
    request_data = {
        "toReplaceItemId": target_item_id,
        "replacementItemId": update_item_id,
        "replacedServiceName": archive_service_name,
        "replaceMetadata": "true" if replace_item_info else "false",
        "createNewItem": "false",
        "f": "json",
    }

    session = getattr(gis, "session", None)
    if session is not None and hasattr(session, "post"):
        response = session.post(endpoint, data=request_data)
        raise_for_status = getattr(response, "raise_for_status", None)
        if callable(raise_for_status):
            raise_for_status()
        response_data = response.json()
    else:
        connection = getattr(gis, "_con", None)
        if connection is None:
            raise RuntimeError("The ArcGIS Online session cannot send a replacement request.")
        response_data = connection.post(endpoint, request_data)

    if not isinstance(response_data, dict):
        raise RuntimeError("ArcGIS Online returned an invalid layer replacement response.")
    error = response_data.get("error")
    if isinstance(error, dict):
        message = str(error.get("message") or "ArcGIS Online rejected the replacement.")
        details = [str(value) for value in (error.get("details") or []) if value]
        if details:
            message += " " + " ".join(details)
        raise RuntimeError(message)
    if response_data.get("success") is not True:
        raise RuntimeError("ArcGIS Online did not confirm that the tile layer was replaced.")
    return response_data


def share_tile_layer(tile_layer_item, options):
    """Apply the requested organization, public, and group sharing settings."""
    sharing_manager = getattr(tile_layer_item, "sharing", None)
    if sharing_manager is None:
        return tile_layer_item.share(
            everyone=options.get("share_everyone", False),
            org=options.get("share_org", False) or options.get("share_everyone", False),
            groups=options.get("group_ids") or None,
        )

    if options.get("share_everyone"):
        sharing_manager.sharing_level = "EVERYONE"
    elif options.get("share_org"):
        sharing_manager.sharing_level = "ORGANIZATION"
    else:
        sharing_manager.sharing_level = "PRIVATE"

    failed_groups = []
    group_manager = sharing_manager.groups
    for group_id in options.get("group_ids") or []:
        if not group_manager.add(group_id):
            current_group_ids = {
                str(getattr(group, "id", group))
                for group in group_manager.list()
            }
            if str(group_id) not in current_group_ids:
                failed_groups.append(group_id)

    return {
        "itemId": str(getattr(tile_layer_item, "id", "") or ""),
        "notSharedWith": failed_groups,
    }
