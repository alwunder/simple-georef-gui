# SimpleGeorefGUI Dependency Summary

This summary is based on a code audit of:
- `simple_georef_gui.py`
- `code/*.py`

`snippets/`, `chatgpt_logs/`, and `docs/` scripts are excluded from runtime dependency decisions.

## Core Runtime Dependencies

These are needed for normal application operation:

- `Pillow` (`PIL`)
- `numpy`
- `pyproj`

## Optional Runtime Dependencies

These are loaded only by specific workflows:

- `PyMuPDF` (`fitz`): PDF input support
- `pywebview` (`webview`): embedded map picker window
- `GDAL` (`osgeo`): most vector export and layer-inspection workflows
- `arcgis`: ArcGIS Online integration/export
- `arcpy`: ArcGIS Pro / File Geodatabase workflows (environment-specific)

## Standard Library Dependencies

- `csv`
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

## Requirements File Mapping

- `requirements-core.txt`:
  - Pillow
  - numpy
  - pyproj
  - PyMuPDF
- `requirements-optional.txt`:
  - pywebview
  - arcgis
  - GDAL
- `requirements-all.txt`:
  - core + pip-installable optional packages

Notes:
- `PyMuPDF` is used for optional PDF loading and can remain installed in core requirements if desired.
- `arcpy` is intentionally excluded from requirements files because it is typically provided by ArcGIS Pro environments.
