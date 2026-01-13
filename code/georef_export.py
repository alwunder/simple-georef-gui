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
                    "attributes": {"image_name": image_name},
                }
            )

    if image_extent_coords:
        extent_ring = _normalize_polygon(image_extent_coords)
        if extent_ring:
            payload["features"].append(
                {
                    "name": "image_extent_aoi",
                    "geometry": extent_ring,
                    "attributes": {"image_name": image_name},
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
) -> Dict[str, str]:
    """Export features using GDAL and ArcGIS API for Python when available."""
    if output_format == "File Geodatabase feature class":
        arcgis_result = export_features_with_arcgis(
            payload,
            output_path,
            append=append,
            attribute_field=attribute_field,
        )
        if arcgis_result and arcgis_result.get("success"):
            return arcgis_result

    return export_features_with_gdal(
        payload,
        output_path,
        output_format,
        append=append,
        attribute_field=attribute_field,
    )


def export_features_with_gdal(
    payload: Dict[str, Any],
    output_path: str,
    output_format: str,
    append: bool = False,
    attribute_field: Optional[str] = None,
) -> Dict[str, str]:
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
        field_defn = ogr.FieldDefn("image_name", ogr.OFTString)
        field_defn.SetWidth(255)
        layer.CreateField(field_defn)

    attribute_field_name = _resolve_attribute_field(layer, attribute_field)

    for feature_payload in payload.get("features", []):
        geometry = _build_polygon_geometry(ogr, feature_payload.get("geometry", []))
        if geometry is None:
            continue
        feature = ogr.Feature(layer.GetLayerDefn())
        if attribute_field_name:
            feature.SetField(attribute_field_name, payload.get("image_name"))
        feature.SetGeometry(geometry)
        layer.CreateFeature(feature)
        feature = None

    dataset = None
    return {"success": True, "message": "Vector features exported successfully."}


def export_features_with_arcgis(
    payload: Dict[str, Any],
    output_path: str,
    append: bool = False,
    attribute_field: Optional[str] = None,
) -> Optional[Dict[str, str]]:
    arcgis_module = _get_arcgis_module()
    if arcgis_module is None:
        return None

    try:
        from arcgis.features import FeatureSet
    except Exception:
        return None

    spatial_reference = {}
    epsg_code = payload.get("spatial_reference", {}).get("epsg")
    if epsg_code:
        try:
            spatial_reference = {"wkid": int(epsg_code)}
        except ValueError:
            spatial_reference = {}

    features = []
    for feature_payload in payload.get("features", []):
        geometry = feature_payload.get("geometry") or []
        if len(geometry) < 4:
            continue
        rings = [[list(coord) for coord in geometry]]
        attributes = dict(feature_payload.get("attributes", {}))
        if attribute_field and "image_name" in attributes:
            attributes[attribute_field] = attributes.pop("image_name")
        features.append({"geometry": {"rings": rings, "spatialReference": spatial_reference}, "attributes": attributes})

    if not features:
        return {"success": False, "message": "No features available to export."}

    try:
        feature_set = FeatureSet(features=features, geometry_type="esriGeometryPolygon", spatial_reference=spatial_reference)
        result = feature_set.save(output_path, append=append)
    except Exception as exc:
        return {"success": False, "message": f"ArcGIS API export failed: {exc}"}

    if isinstance(result, str):
        return {"success": True, "message": f"Vector features exported to {result}."}

    return {"success": True, "message": "Vector features exported successfully."}


def list_polygon_layers(output_path: str, output_format: str) -> List[str]:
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


def list_layer_fields(output_path: str, output_format: str, layer_name: str) -> List[str]:
    ogr, _ = _get_gdal_modules()
    if ogr is None:
        return []
    dataset_path, _ = _split_dataset_and_layer(output_path, output_format, None)
    dataset = ogr.Open(dataset_path, 0)
    if dataset is None:
        return []
    layer = _get_existing_layer(dataset, layer_name)
    if layer is None:
        return []
    layer_defn = layer.GetLayerDefn()
    return [layer_defn.GetFieldDefn(idx).GetName() for idx in range(layer_defn.GetFieldCount())]


def _get_gdal_modules():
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


def _get_arcgis_module():
    if importlib.util.find_spec("arcgis") is None:
        return None
    return importlib.import_module("arcgis")


def _get_gdal_driver_name(output_format: str) -> Optional[str]:
    return {
        "GeoJSON": "GeoJSON",
        "KML/KMZ": "KML",
        "Shapefile": "ESRI Shapefile",
        "OGC GeoPackage": "GPKG",
        "File Geodatabase feature class": "FileGDB",
    }.get(output_format)


def _split_dataset_and_layer(
    output_path: str,
    output_format: str,
    fallback_layer_name: Optional[str],
) -> Tuple[str, str]:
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
    layer = dataset.GetLayerByName(layer_name)
    if layer is not None:
        return layer
    if dataset.GetLayerCount() == 1:
        return dataset.GetLayerByIndex(0)
    return None


def _build_polygon_geometry(ogr_module, coords: Iterable[Tuple[float, float]]):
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
    if layer is None:
        return None
    layer_defn = layer.GetLayerDefn()
    available_fields = [layer_defn.GetFieldDefn(idx).GetName() for idx in range(layer_defn.GetFieldCount())]
    if "image_name" in available_fields:
        return "image_name"
    if attribute_field and attribute_field in available_fields:
        return attribute_field
    return None


def _normalize_polygon(coords: Iterable[Tuple[float, float]]) -> Optional[List[Tuple[float, float]]]:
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
