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

- `PyMuPDF>=1.24.3` (`pymupdf`): PDF input support through the supported import name
- `pywebview` (`webview`): embedded map picker window
- `GDAL` (`osgeo`): most vector export and layer-inspection workflows, plus projected-raster NoData masking for hosted tile publishing
- `arcgis`: ArcGIS Online authentication, hosted feature export, hosted tile publishing, and tile-cache job monitoring
- `arcpy`: ArcGIS Pro / File Geodatabase workflows and local Web Mercator tile-package generation (environment-specific)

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
- `re`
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
  - `PyMuPDF>=1.24.3`
- `requirements-optional.txt`:
  - pywebview
  - arcgis
  - GDAL
- `requirements-all.txt`:
  - core + pip-installable optional packages
- `requirements-arcgis-pro.txt`:
  - `pyproj`
  - `PyMuPDF>=1.24.3`
  - `pywebview==6.2.1`
- `deployment/constraints-arcgis-pro.txt`:
  - `pythonnet==3.1.0`
  - `clr_loader==0.3.1`
  - `proxy_tools==0.1.0`
  - used only by the Windows per-user ArcGIS Pro deployment helper; native dependencies remain wheel-only and pure-Python `proxy_tools` is the only allowed source distribution

Notes:
- Tennessee Carter coordinate conversion is bundled as a standard-library-only module and adds no package requirement.
- `PyMuPDF>=1.24.3` is used for optional PDF loading. The minimum release exposes the supported `pymupdf` import, so the application does not use the deprecated `fitz` name.
- `arcpy` is intentionally excluded from requirements files because it is typically provided by ArcGIS Pro environments. It is required, together with `arcgis` and GDAL, for hosted web tile publishing.
- The ArcGIS Pro deployment must not use `requirements-all.txt`: NumPy, Pillow, ArcGIS API, GDAL, and ArcPy remain Esri-managed packages from the copied Pro environment. See [Windows Deployment Guide](windows_deployment.md).
- Managed add-on installation uses normal dependency satisfaction, records relevant versions before and after, and runs `pip check`; top-level repair does not force-reinstall the dependency graph.
