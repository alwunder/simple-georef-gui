# Dependency Evidence

Import evidence was collected from `simple_georef_gui.py` and `code/*.py`.

## Third-Party Packages Found

- `Pillow` (`PIL`)
  - `code/georef_actions.py`
  - `code/georef_canvas.py`
  - `code/georef_main.py`
  - `code/georef_menus.py`

- `numpy`
  - `code/georef_crs_trans.py`
  - `code/georef_export.py`
  - `code/georef_main.py`

- `pyproj`
  - `code/georef_crs_trans.py`
  - lazy imports in `code/georef_actions.py`
  - lazy import helper in `code/georef_export.py`

- `PyMuPDF` (`pymupdf`)
  - lazy discovery/import in `code/georef_actions.py` via `importlib.util.find_spec("pymupdf")`

- `pywebview` (`webview`)
  - lazy imports in `code/georef_map_picker.py`

- `GDAL` (`osgeo`)
  - lazy imports in `code/georef_export.py`

- `arcgis`
  - lazy imports in `code/georef_actions.py`

- `arcpy`
  - dynamic module load in `code/georef_export.py`

## Local Package Imports

- `code.georef_main`
- `code.georef_actions`
- `code.georef_canvas`
- `code.georef_crs_trans`
- `code.georef_export`
- `code.georef_gcptable`
- `code.georef_map_picker`
- `code.georef_menus`

## Scope Note

Legacy scripts under `snippets/` are excluded from runtime dependency requirements.
