# SimpleGeorefGUI Dependency Summary

## Scope reviewed
Scanned the project entrypoint and Python modules in `code/`.
Legacy/testing scripts under `snippets/` were excluded from the main dependency recommendations.

## Core third-party dependencies

### Required for main application
- `Pillow` (`PIL`): image loading, TIFF handling, and Tk image rendering
- `numpy`: affine math and coordinate calculations
- `pyproj`: CRS lookup and coordinate transformation

### Optional / feature-based dependencies
- `PyMuPDF` (`fitz`): optional PDF loading support
- `pywebview` (`webview`): optional embedded map picker window
- `GDAL` (`osgeo`): optional export to GeoJSON/KML/Shapefile/GeoPackage and layer inspection helpers
- `arcgis`: optional ArcGIS Online sign-in and hosted feature layer workflows
- `arcpy`: optional File Geodatabase feature class export and some ArcGIS Pro-backed workflows

## Standard library dependencies
- `csv`
- `dataclasses`
- `http.server`
- `importlib`
- `json`
- `math`
- `multiprocessing`
- `os`
- `pathlib`
- `queue`
- `socket`
- `tempfile`
- `threading`
- `time`
- `tkinter`
- `traceback`
- `typing`
- `urllib`
- `warnings`

## Local modules
- `code.georef_main`
- `code.georef_actions`
- `code.georef_canvas`
- `code.georef_crs_trans`
- `code.georef_export`
- `code.georef_gcptable`
- `code.georef_map_picker`
- `code.georef_menus`

## Per-module dependency summary
- `simple_georef_gui.py`: entrypoint; launches `code.georef_main`
- `georef_main.py`: main Tk app, UI bootstrap, image display setup, georeferencing math orchestration
- `georef_actions.py`: most app actions; file open/save, export dialogs, ArcGIS Online login, PDF handling, map picker launch
- `georef_canvas.py`: zoom/pan image canvas for Tk
- `georef_crs_trans.py`: CRS metadata, coordinate transforms, affine solve helpers, worldfile output
- `georef_export.py`: feature payload creation and export via GDAL / ArcPy
- `georef_gcptable.py`: ground control point table UI
- `georef_map_picker.py`: localhost server + pywebview host for embedded ArcGIS map picker
- `georef_menus.py`: menus, toolbar, icons, tooltips

## Practical installation notes
- `tkinter` is part of the Python standard library, but on some systems it must be installed separately with the OS Python packages.
- `GDAL`, `arcgis`, and especially `arcpy` can be environment-sensitive and are best treated as optional extras unless those export features are required.
- `arcpy` usually implies an ArcGIS Pro / Esri-managed Python environment rather than a normal pip install.

## Suggested documentation wording
This project depends primarily on Pillow, NumPy, and PyProj for image display, affine/georeferencing math, and coordinate reference system transformations. Optional features add support for PDF import (PyMuPDF), embedded web map selection (pywebview), vector export through GDAL, ArcGIS Online integration through the ArcGIS API for Python, and File Geodatabase export through ArcPy.

## Suggested minimal requirements
```txt
Pillow
numpy
pyproj
```

## Suggested optional extras
```txt
PyMuPDF      # PDF import
pywebview    # embedded map picker window
GDAL         # vector export and layer inspection
arcgis       # ArcGIS Online integration
```

## Suggested caveat
Do not list `arcpy` as a normal pip dependency unless your deployment explicitly targets an ArcGIS Pro Python environment.
