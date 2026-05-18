"""Functions for export engine of Simple Georef GUI."""

from __future__ import annotations

import importlib
import os
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np

from .georef_crs_trans import apply_affine


EXPORT_FORMATS = (
    "GeoJSON",
    "KML/KMZ",
    "Shapefile",
    "OGC GeoPackage",
    "File Geodatabase feature class",
    "ArcGIS Online Hosted Feature Layer",
)


def build_feature_export_payload(
    image_name: str,
    epsg_code: Optional[str],
    custom_aoi_coords: Optional[Iterable[Tuple[float, float]]] = None,
    image_extent_coords: Optional[Iterable[Tuple[float, float]]] = None,
) -> Dict[str, Any]:
    """Create the export payload dictionary for feature writers."""
    payload: Dict[str, Any] = {
        "image_name": image_name,
        "spatial_reference": {"epsg": epsg_code},
        "features": [],
    }

    if custom_aoi_coords:
        custom_ring = _normalize_polygon(custom_aoi_coords)
        if custom_ring:
            payload["features"].append(
                {
                    "name": "custom_aoi",
                    "geometry": custom_ring,
                    "attributes": {"image_name": image_name, "aoi_type": "custom"},
                }
            )

    if image_extent_coords:
        extent_ring = _normalize_polygon(image_extent_coords)
        if extent_ring:
            payload["features"].append(
                {
                    "name": "image_extent_aoi",
                    "geometry": extent_ring,
                    "attributes": {"image_name": image_name, "aoi_type": "image"},
                }
            )

    return payload


def calculate_image_extent_coords(
    affine_matrix: np.ndarray,
    translation_vector: np.ndarray,
    image_width: int,
    image_height: int,
) -> List[Tuple[float, float]]:
    """Calculate map coordinates for the image extent polygon."""
    max_x = max(0, int(image_width) - 1)
    max_y = max(0, int(image_height) - 1)
    pixel_coords = np.array([[0, 0], [max_x, 0], [max_x, max_y], [0, max_y]], float)
    map_coords = apply_affine(affine_matrix, translation_vector, pixel_coords)
    return [tuple(map(float, pt)) for pt in map_coords]


def export_features(
    payload: Dict[str, Any],
    output_path: str,
    output_format: str,
    append: bool = False,
    attribute_field: Optional[str] = None,
    attribute_mapping: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Export features using GDAL and ArcPy when available."""
    if output_format == "File Geodatabase feature class":
        arcpy_result = export_features_with_arcpy(
            payload,
            output_path,
            append=append,
            attribute_field=attribute_field,
            attribute_mapping=attribute_mapping,
        )
        if arcpy_result and arcpy_result.get("success"):
            return arcpy_result

    return export_features_with_gdal(
        payload,
        output_path,
        output_format,
        append=append,
        attribute_field=attribute_field,
        attribute_mapping=attribute_mapping,
    )


def transform_payload(
    payload: Dict[str, Any],
    source_epsg: Optional[str],
    target_epsg: Optional[str],
) -> Dict[str, Any]:
    """Reproject payload geometries from source EPSG to target EPSG."""
    if not source_epsg or not target_epsg or source_epsg == target_epsg:
        return payload
    transformer = _get_pyproj_transformer(source_epsg, target_epsg)
    if transformer is None:
        return payload
    transformed = {
        "image_name": payload.get("image_name"),
        "spatial_reference": {"epsg": target_epsg},
        "features": [],
    }
    for feature_payload in payload.get("features", []):
        geometry = feature_payload.get("geometry", [])
        if not geometry:
            continue
        transformed_coords = []
        for x_coord, y_coord in geometry:
            try:
                new_x, new_y = transformer.transform(x_coord, y_coord)
            except Exception:
                new_x, new_y = x_coord, y_coord
            transformed_coords.append((float(new_x), float(new_y)))
        transformed["features"].append(
            {
                "name": feature_payload.get("name"),
                "geometry": transformed_coords,
                "attributes": dict(feature_payload.get("attributes", {})),
            }
        )
    return transformed


def export_features_with_gdal(
    payload: Dict[str, Any],
    output_path: str,
    output_format: str,
    append: bool = False,
    attribute_field: Optional[str] = None,
    attribute_mapping: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Export AOI polygons using GDAL/OGR drivers."""
    ogr, osr = _get_gdal_modules()
    if ogr is None or osr is None:
        return {"success": False, "message": "GDAL (osgeo) is not available for export."}

    driver_name = _get_gdal_driver_name(output_format)
    if not driver_name:
        return {"success": False, "message": f"Unsupported export format: {output_format}."}

    dataset_path, layer_name = _split_dataset_and_layer(output_path, output_format, payload.get("image_name"))
    driver = ogr.GetDriverByName(driver_name)
    if driver is None:
        return {"success": False, "message": f"GDAL driver {driver_name} is not available."}

    dataset = None
    layer = None
    if append and os.path.exists(dataset_path):
        dataset = ogr.Open(dataset_path, 1)
        if dataset is None:
            return {"success": False, "message": f"Unable to open dataset: {dataset_path}."}
        layer = _get_existing_layer(dataset, layer_name)
        if layer is None:
            return {"success": False, "message": f"Layer '{layer_name}' not found in {dataset_path}."}
    else:
        dataset_exists = os.path.exists(dataset_path)
        multi_layer_format = output_format in {"OGC GeoPackage", "File Geodatabase feature class"}
        if output_format == "GeoJSON" and dataset_exists:
            try:
                os.remove(dataset_path)
                dataset_exists = False
            except Exception:
                pass
        if dataset_exists and multi_layer_format:
            dataset = ogr.Open(dataset_path, 1)
        else:
            if dataset_exists:
                try:
                    driver.DeleteDataSource(dataset_path)
                except Exception:
                    pass
            dataset = driver.CreateDataSource(dataset_path)
        if dataset is None:
            return {"success": False, "message": f"Unable to create dataset: {dataset_path}."}

        if multi_layer_format:
            existing_layer = dataset.GetLayerByName(layer_name)
            if existing_layer is not None:
                try:
                    dataset.DeleteLayer(existing_layer.GetName())
                except Exception:
                    return {"success": False, "message": f"Layer '{layer_name}' already exists in {dataset_path}."}

        spatial_reference = _build_spatial_reference(osr, payload.get("spatial_reference", {}))
        layer = dataset.CreateLayer(layer_name, spatial_reference, ogr.wkbPolygon)
        if layer is None:
            return {"success": False, "message": "Unable to create output layer."}
        image_field_defn = ogr.FieldDefn("image_name", ogr.OFTString)
        image_field_defn.SetWidth(255)
        layer.CreateField(image_field_defn)
        aoi_field_defn = ogr.FieldDefn("aoi_type", ogr.OFTString)
        aoi_field_defn.SetWidth(40)
        layer.CreateField(aoi_field_defn)

    attribute_field_name = _resolve_attribute_field(layer, attribute_field)
    aoi_field_name = _resolve_optional_field(layer, "aoi_type")
    layer_defn = layer.GetLayerDefn()
    available_field_names = {
        layer_defn.GetFieldDefn(index).GetName()
        for index in range(layer_defn.GetFieldCount())
    }

    for feature_payload in payload.get("features", []):
        geometry = _build_polygon_geometry(ogr, feature_payload.get("geometry", []))
        if geometry is None:
            continue
        feature = ogr.Feature(layer_defn)
        feature_attributes = dict(feature_payload.get("attributes", {}))
        if attribute_field_name:
            feature.SetField(attribute_field_name, payload.get("image_name"))
        if aoi_field_name:
            feature.SetField(aoi_field_name, feature_attributes.get("aoi_type"))
        if attribute_mapping:
            for target_field_name, source_field_name in attribute_mapping.items():
                if target_field_name not in available_field_names:
                    continue
                source_value = feature_attributes.get(source_field_name)
                if source_value is None:
                    continue
                feature.SetField(target_field_name, source_value)
        feature.SetGeometry(geometry)
        layer.CreateFeature(feature)
        feature = None

    dataset = None
    return {"success": True, "message": "Vector features exported successfully."}


def export_features_with_arcpy(
    payload: Dict[str, Any],
    output_path: str,
    append: bool = False,
    attribute_field: Optional[str] = None,
    attribute_mapping: Optional[Dict[str, str]] = None,
) -> Optional[Dict[str, str]]:
    """Export AOI polygons with ArcPy when ArcGIS Pro tooling is available."""
    arcpy_module = _get_arcpy_module()
    if arcpy_module is None:
        return None

    dataset_path, layer_name = _split_dataset_and_layer(output_path, "File Geodatabase feature class", None)
    try:
        spatial_ref = None
        epsg_code = payload.get("spatial_reference", {}).get("epsg")
        if epsg_code:
            spatial_ref = arcpy_module.SpatialReference(int(epsg_code))

        target_path = _build_arcpy_layer_path(dataset_path, layer_name)
        if append and arcpy_module.Exists(target_path):
            target_path = target_path
        else:
            if arcpy_module.Exists(target_path):
                arcpy_module.management.Delete(target_path)
            out_path, out_name = _split_arcpy_output_path(dataset_path, layer_name)
            target_path = arcpy_module.management.CreateFeatureclass(
                out_path,
                out_name,
                "POLYGON",
                spatial_reference=spatial_ref,
            )[0]

        field_names = [field.name for field in arcpy_module.ListFields(target_path)]
        lowered_field_lookup = {field_name.lower(): field_name for field_name in field_names}

        if attribute_field and attribute_field.lower() in lowered_field_lookup:
            image_field_name = lowered_field_lookup[attribute_field.lower()]
        elif "image_name" in lowered_field_lookup:
            image_field_name = lowered_field_lookup["image_name"]
        else:
            image_field_name = "image_name"

        if image_field_name not in field_names:
            arcpy_module.management.AddField(target_path, image_field_name, "TEXT", field_length=255)
            field_names.append(image_field_name)
            lowered_field_lookup[image_field_name.lower()] = image_field_name

        aoi_field_name = lowered_field_lookup.get("aoi_type") or "aoi_type"
        if aoi_field_name not in field_names:
            arcpy_module.management.AddField(target_path, aoi_field_name, "TEXT", field_length=40)
            field_names.append(aoi_field_name)
            lowered_field_lookup[aoi_field_name.lower()] = aoi_field_name

        extra_fields = []
        if attribute_mapping:
            for target_field_name in attribute_mapping.keys():
                if target_field_name in field_names and target_field_name not in {image_field_name, aoi_field_name}:
                    extra_fields.append(target_field_name)

        fields = ["SHAPE@", image_field_name, aoi_field_name] + extra_fields
        cursor = arcpy_module.da.InsertCursor(target_path, fields)
        for feature_payload in payload.get("features", []):
            geometry = feature_payload.get("geometry") or []
            if len(geometry) < 4:
                continue
            array = arcpy_module.Array([arcpy_module.Point(x, y) for x, y in geometry])
            polygon = arcpy_module.Polygon(array, spatial_ref)
            feature_attributes = dict(feature_payload.get("attributes", {}))
            row_values = [polygon, payload.get("image_name"), feature_attributes.get("aoi_type")]
            for target_field_name in extra_fields:
                source_field_name = attribute_mapping.get(target_field_name)
                row_values.append(feature_attributes.get(source_field_name))
            cursor.insertRow(row_values)
        del cursor
    except Exception as exc:
        return {"success": False, "message": f"ArcPy export failed: {exc}"}

    return {"success": True, "message": "Vector features exported successfully."}


def list_polygon_layers(output_path: str, output_format: str) -> List[str]:
    """List polygon layer names from an existing vector dataset."""
    ogr, _ = _get_gdal_modules()
    if ogr is None:
        return []
    dataset_path, _ = _split_dataset_and_layer(output_path, output_format, None)
    dataset = ogr.Open(dataset_path, 0)
    if dataset is None:
        return []
    polygon_layers = []
    for idx in range(dataset.GetLayerCount()):
        layer = dataset.GetLayerByIndex(idx)
        if layer is None:
            continue
        geom_type = layer.GetGeomType()
        if geom_type in (ogr.wkbPolygon, ogr.wkbMultiPolygon):
            polygon_layers.append(layer.GetName())
    return polygon_layers


def list_gpkg_layers(gpkg_path: str) -> List[str]:
    """List all layer names in a GeoPackage."""
    ogr, _ = _get_gdal_modules()
    if ogr is None:
        return []
    dataset = ogr.Open(gpkg_path, 0)
    if dataset is None:
        return []
    return [dataset.GetLayerByIndex(idx).GetName() for idx in range(dataset.GetLayerCount())]


def list_gdb_layer_tree(gdb_path: str) -> Dict[str, Any]:
    """Return nested group/layer metadata for a File Geodatabase."""
    gdal_module = _get_gdal_module()
    if gdal_module is None:
        return {"name": os.path.basename(gdb_path), "groups": [], "layers": []}
    try:
        dataset = gdal_module.OpenEx(
            gdb_path,
            gdal_module.OF_VECTOR,
            allowed_drivers=["OpenFileGDB", "FileGDB"],
        )
    except RuntimeError as exc:
        error_text = str(exc).lower()
        error_code = "permission_denied" if "permission" in error_text else "open_failed"
        return {"name": os.path.basename(gdb_path), "groups": [], "layers": [], "error": error_code}
    if dataset is None or not hasattr(dataset, "GetRootGroup"):
        return {"name": os.path.basename(gdb_path), "groups": [], "layers": [], "empty": True}
    root = dataset.GetRootGroup()
    tree = _build_group_tree(root, os.path.basename(gdb_path))
    if not tree.get("groups") and not tree.get("layers"):
        tree["empty"] = True
    return tree


def list_layer_fields(output_path: str, output_format: str, layer_name: str) -> List[str]:
    """List field names for a specific vector layer."""
    ogr, _ = _get_gdal_modules()
    if ogr is None:
        return []
    dataset_path, _ = _split_dataset_and_layer(output_path, output_format, None)
    dataset = _open_vector_dataset(dataset_path, output_format)
    if dataset is None:
        return []
    layer = _get_existing_layer(dataset, layer_name)
    if layer is None:
        return []
    layer_defn = layer.GetLayerDefn()
    return [layer_defn.GetFieldDefn(idx).GetName() for idx in range(layer_defn.GetFieldCount())]


def get_layer_epsg(output_path: str, output_format: str, layer_name: str) -> Optional[str]:
    """Return the layer EPSG code when available."""
    ogr, _ = _get_gdal_modules()
    if ogr is None:
        return None
    dataset_path, _ = _split_dataset_and_layer(output_path, output_format, None)
    dataset = _open_vector_dataset(dataset_path, output_format)
    if dataset is None:
        return None
    layer = _get_existing_layer(dataset, layer_name)
    if layer is None:
        return None
    spatial_ref = layer.GetSpatialRef()
    if spatial_ref is None:
        return None
    epsg_code = spatial_ref.GetAuthorityCode(None)
    if epsg_code:
        return str(epsg_code)
    try:
        spatial_ref.AutoIdentifyEPSG()
    except Exception:
        return None
    epsg_code = spatial_ref.GetAuthorityCode(None)
    if epsg_code:
        return str(epsg_code)
    return None


def _get_gdal_modules():
    """Load ``ogr`` and ``osr`` from ``osgeo`` if GDAL is installed."""
    ogr_spec = importlib.util.find_spec("osgeo")
    if ogr_spec is None:
        return None, None
    try:
        from osgeo import gdal, ogr, osr
    except Exception:
        return None, None
    try:
        gdal.UseExceptions()
    except Exception:
        pass
    return ogr, osr


def _get_gdal_module():
    """Load ``gdal`` from ``osgeo`` if installed."""
    ogr_spec = importlib.util.find_spec("osgeo")
    if ogr_spec is None:
        return None
    try:
        from osgeo import gdal
    except Exception:
        return None
    try:
        gdal.UseExceptions()
    except Exception:
        pass
    return gdal


def _get_arcpy_module():
    """Load ArcPy only when available in the current Python environment."""
    if importlib.util.find_spec("arcpy") is None:
        return None
    return importlib.import_module("arcpy")


def _get_pyproj_transformer(source_epsg: str, target_epsg: str):
    """Create a pyproj transformer from source to target EPSG."""
    try:
        from pyproj import CRS, Transformer
    except Exception:
        return None
    try:
        source_crs = CRS.from_user_input(f"EPSG:{source_epsg}")
        target_crs = CRS.from_user_input(f"EPSG:{target_epsg}")
        return Transformer.from_crs(source_crs, target_crs, always_xy=True)
    except Exception:
        return None


def _get_gdal_driver_name(output_format: str) -> Optional[str]:
    """Map UI export format labels to GDAL driver names."""
    return {
        "GeoJSON": "GeoJSON",
        "KML/KMZ": "KML",
        "Shapefile": "ESRI Shapefile",
        "OGC GeoPackage": "GPKG",
        "File Geodatabase feature class": "FileGDB",
    }.get(output_format)


def _open_vector_dataset(dataset_path: str, output_format: str):
    """Open a vector dataset in read mode for the requested output type."""
    if output_format != "File Geodatabase feature class":
        ogr, _ = _get_gdal_modules()
        if ogr is None:
            return None
        return ogr.Open(dataset_path, 0)
    gdal_module = _get_gdal_module()
    if gdal_module is None:
        return None
    return gdal_module.OpenEx(
        dataset_path,
        gdal_module.OF_VECTOR,
        allowed_drivers=["OpenFileGDB", "FileGDB"],
    )


def _build_arcpy_layer_path(dataset_path: str, layer_name: str) -> str:
    """Build ArcPy layer path from geodatabase path and optional layer name."""
    if not layer_name:
        return dataset_path
    parts = [dataset_path] + [segment for segment in layer_name.split("/") if segment]
    return os.path.join(*parts)


def _split_arcpy_output_path(dataset_path: str, layer_name: str) -> Tuple[str, str]:
    """Split ArcPy output into target workspace path and feature class name."""
    parts = [segment for segment in layer_name.split("/") if segment]
    if len(parts) > 1:
        out_path = os.path.join(dataset_path, *parts[:-1])
        out_name = parts[-1]
    else:
        out_path = dataset_path
        out_name = parts[0] if parts else "export_features"
    return out_path, out_name


def _build_group_tree(group, group_name: str) -> Dict[str, Any]:
    """Recursively build a serializable tree from GDAL group metadata."""
    tree = {"name": group_name, "groups": [], "layers": []}
    try:
        layer_names = group.GetVectorLayerNames()
    except Exception:
        layer_names = []
    tree["layers"] = list(layer_names or [])
    try:
        group_names = group.GetGroupNames()
    except Exception:
        group_names = []
    for name in group_names or []:
        try:
            subgroup = group.OpenGroup(name)
        except Exception:
            subgroup = None
        if subgroup:
            tree["groups"].append(_build_group_tree(subgroup, name))
    return tree


def _split_dataset_and_layer(
    output_path: str,
    output_format: str,
    fallback_layer_name: Optional[str],
) -> Tuple[str, str]:
    """Split output path into dataset path and layer name."""
    if "|" in output_path:
        dataset_path, layer_name = output_path.split("|", 1)
        return dataset_path.strip(), layer_name.strip()
    if output_format == "File Geodatabase feature class":
        normalized_path = output_path.replace("\\", "/")
        gdb_index = normalized_path.lower().find(".gdb")
        if gdb_index != -1:
            gdb_root = normalized_path[: gdb_index + 4]
            remainder = normalized_path[gdb_index + 5 :].strip("/")
            layer_name = remainder or (fallback_layer_name or "export_features")
            return gdb_root, layer_name

    if output_format in {"Shapefile", "OGC GeoPackage"}:
        layer_name = os.path.splitext(os.path.basename(output_path))[0]
    else:
        layer_name = os.path.splitext(os.path.basename(output_path))[0] or (fallback_layer_name or "export_features")
    return output_path, layer_name


def _build_spatial_reference(osr_module, spatial_reference: Dict[str, Any]):
    """Construct an OSR spatial reference from ``{'epsg': <code>}`` payload data."""
    epsg_code = spatial_reference.get("epsg")
    if not epsg_code:
        return None
    spatial_ref = osr_module.SpatialReference()
    try:
        spatial_ref.ImportFromEPSG(int(epsg_code))
    except Exception:
        return None
    return spatial_ref


def _get_existing_layer(dataset, layer_name: str):
    """Get an existing layer by name, or the only layer when unambiguous."""
    layer = dataset.GetLayerByName(layer_name)
    if layer is not None:
        return layer
    if dataset.GetLayerCount() == 1:
        return dataset.GetLayerByIndex(0)
    return None


def _build_polygon_geometry(ogr_module, coords: Iterable[Tuple[float, float]]):
    """Build an OGR polygon geometry from ring coordinates."""
    ring = ogr_module.Geometry(ogr_module.wkbLinearRing)
    coord_list = list(coords)
    if len(coord_list) < 4:
        return None
    for x_coord, y_coord in coord_list:
        ring.AddPoint(float(x_coord), float(y_coord))
    polygon = ogr_module.Geometry(ogr_module.wkbPolygon)
    polygon.AddGeometry(ring)
    return polygon


def _resolve_attribute_field(layer, attribute_field: Optional[str]) -> Optional[str]:
    """Resolve the image name field from a target layer schema."""
    if layer is None:
        return None
    layer_defn = layer.GetLayerDefn()
    available_fields = [layer_defn.GetFieldDefn(idx).GetName() for idx in range(layer_defn.GetFieldCount())]
    lowered_lookup = {field_name.lower(): field_name for field_name in available_fields}
    if "image_name" in lowered_lookup:
        return lowered_lookup["image_name"]
    if attribute_field and attribute_field.lower() in lowered_lookup:
        return lowered_lookup[attribute_field.lower()]
    return None


def _resolve_optional_field(layer, field_name: str) -> Optional[str]:
    """Resolve an optional field using case-insensitive field matching."""
    if layer is None:
        return None
    layer_defn = layer.GetLayerDefn()
    available_fields = [layer_defn.GetFieldDefn(idx).GetName() for idx in range(layer_defn.GetFieldCount())]
    lowered_lookup = {available_field.lower(): available_field for available_field in available_fields}
    return lowered_lookup.get(field_name.lower())


def _normalize_polygon(coords: Iterable[Tuple[float, float]]) -> Optional[List[Tuple[float, float]]]:
    """Normalize polygon coordinates and ensure closed ring ordering."""
    if not coords:
        return None
    cleaned = []
    for coord in coords:
        if coord is None or len(coord) < 2:
            continue
        cleaned.append((float(coord[0]), float(coord[1])))
    if len(cleaned) < 3:
        return None
    if cleaned[0] != cleaned[-1]:
        cleaned.append(cleaned[0])
    return cleaned
