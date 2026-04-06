# Dependency evidence table

Scanned scope: only `.py` files inside the `code/` folder.

## Third-party dependencies with evidence

### GDAL

- `osgeo` in `georef_export.py:425`
- `osgeo` in `georef_export.py:440`

### Pillow

- `PIL` in `georef_actions.py:19`
- `PIL.TiffImagePlugin` in `georef_actions.py:20`
- `PIL` in `georef_canvas.py:7`
- `PIL` in `georef_main.py:10`
- `PIL` in `georef_menus.py:5`

### arcgis

- `arcgis.gis` in `georef_actions.py:3413`
- `arcgis.features` in `georef_actions.py:3793`

### numpy

- `numpy` in `georef_crs_trans.py:6`
- `numpy` in `georef_export.py:9`
- `numpy` in `georef_main.py:9`

### pyproj

- `pyproj` in `georef_actions.py:1773`
- `pyproj` in `georef_actions.py:2816`
- `pyproj` in `georef_crs_trans.py:3`
- `pyproj` in `georef_export.py:458`

### pywebview

- `webview` in `georef_map_picker.py:146`
- `webview` in `georef_map_picker.py:168`

## Local module imports

### `.`

- imported in `georef_main.py:12`

### `.georef_canvas`

- imported in `georef_actions.py:22`

### `.georef_crs_trans`

- imported in `georef_actions.py:23`
- imported in `georef_export.py:11`
- imported in `georef_main.py:13`

### `.georef_export`

- imported in `georef_actions.py:24`

### `.georef_gcptable`

- imported in `georef_main.py:19`

### `.georef_map_picker`

- imported in `georef_actions.py:1510`

## Standard library modules used

`__future__`, `csv`, `dataclasses`, `http`, `importlib`, `json`, `math`, `multiprocessing`, `os`, `pathlib`, `queue`, `socket`, `tempfile`, `threading`, `time`, `tkinter`, `traceback`, `typing`, `urllib`, `warnings`

## Packaging notes

- `Pillow`, `numpy`, and `pyproj` are true core runtime dependencies used across the main workflow.
- `pywebview` is only needed for the embedded map picker in `georef_map_picker.py`.
- `arcgis` is imported lazily in `georef_actions.py`, so ArcGIS Online features are optional but will fail without that package.
- `GDAL` is imported lazily from `osgeo` in `georef_export.py`, so GIS export features are optional but will fail without GDAL.
- `arcpy` is detected dynamically with `importlib.util.find_spec("arcpy")` and imported with `importlib.import_module("arcpy")` in `georef_export.py`; it is environment-specific and should not usually be placed in a normal pip requirements file.
- No evidence of `fitz` or `pymupdf` imports was found in the scanned `code/` folder.