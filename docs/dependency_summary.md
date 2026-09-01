# SimpleGeorefGUI Dependency Summary

This summary is based on a code audit of:
- `simple_georef_gui.py`
- `code/*.py`

`snippets/`, `chatgpt_logs/`, and `docs/` scripts are excluded from runtime dependency decisions.

`pyproject.toml` is the authoritative source for portable project dependency
metadata. The requirements files remain compatibility/convenience inputs for
existing standalone and ArcGIS Pro workflows during modernization.

## Dependency Authorities And Deployment Profiles

- **Project metadata (`pyproject.toml`):** authoritative project identity,
  Python support, direct dependencies, and optional dependency groups.
- **Reproducible resolution (`uv.lock`):** committed resolution used by Python
  Deployment Builder (PDB). It uses universal-lock semantics, so packages for
  unselected optional extras can appear in the file without being installed.
- **Selected standalone profile (core + map):** Windows x86_64 and Python 3.12,
  synchronized with `--extra map --no-dev`. This profile does not select
  `arcgis`, GDAL, ArcPy, or development dependencies.
- **External reviewed artifact
  (`proxy_tools-0.1.0-py3-none-any.whl`):** required explicitly by PDB because
  PyPI provides `proxy-tools==0.1.0` only as a source distribution. End-user
  source builds remain prohibited by `--no-build`, and the reviewed wheel is
  not stored in this repository.
- **Existing ArcGIS Pro deployment (`requirements-arcgis-pro.txt` and
  `deployment/constraints-arcgis-pro.txt`):** separate vendor-environment
  workflow; it is not the standalone core + map profile.

The committed lock establishes reproducible PDB resolution for the selected
standalone profile. It is not presented as a generic installation command or as
evidence that every package recorded in the universal lock is installed.

## Core Runtime Dependencies

These are needed for normal application operation:

- `Pillow` (`PIL`)
- `numpy`
- `pyproj`
- `PyMuPDF>=1.24.3` (`pymupdf`): supported PDF input

## Optional Runtime Dependencies And Extras

These are loaded only by specific workflows:

- `pywebview>=6,<7` (`webview`): embedded map picker window
- `GDAL` (`osgeo`): most vector export and layer-inspection workflows, plus projected-raster NoData masking for hosted tile publishing
- `arcgis`: ArcGIS Online authentication, hosted feature export, hosted tile publishing, and tile-cache job monitoring
- `arcpy`: ArcGIS Pro / File Geodatabase workflows and local Web Mercator tile-package generation (environment-specific)

The standardized optional groups are:

- `map`: `pywebview>=6,<7`
- `arcgis-online`: ArcGIS API for Python (`arcgis`)
- `gdal`: GDAL Python bindings (`GDAL` / `osgeo`)
- `dev`: current test tooling only; never installed for application runtime

The map extra declares the package imported directly by the application.
`pythonnet` and `clr_loader` are transitive Windows implementation dependencies
of pywebview, while `proxy_tools` is a transitive pure-Python package that is
available only as a source distribution at version 0.1.0. They are not promoted
to direct portable application dependencies. The selected standalone graph and
its reviewed-artifact boundary are recorded above. The exact backend pins remain
in `deployment/constraints-arcgis-pro.txt` for the separately validated ArcGIS
Pro cloning workflow; those constraints are not authority for the standalone
core + map resolution.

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

## Legacy Requirements File Mapping

- `requirements-core.txt`:
  - Pillow
  - numpy
  - pyproj
  - `PyMuPDF>=1.24.3`
- `requirements-optional.txt`:
  - `pywebview>=6,<7`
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
- `pyproject.toml` is authoritative for portable metadata. The duplicated core
  list and portable pywebview range are guarded by static metadata tests while
  the compatibility files remain.
- Tennessee Carter coordinate conversion is bundled as a standard-library-only module and adds no package requirement.
- `PyMuPDF>=1.24.3` supplies supported PDF loading. The application detects a missing install and reports that capability as unavailable, but the normal portable core install includes it. The minimum release exposes the supported `pymupdf` import, so the application does not use the deprecated `fitz` name.
- `arcpy` is intentionally excluded from requirements files because it is typically provided by ArcGIS Pro environments. It is required, together with `arcgis` and GDAL, for hosted web tile publishing.
- The ArcGIS Pro deployment must not use `requirements-all.txt`: NumPy, Pillow, ArcGIS API, GDAL, and ArcPy remain Esri-managed packages from the copied Pro environment. See [Windows Deployment Guide](windows_deployment.md).
- Managed add-on installation uses normal dependency satisfaction, records relevant versions before and after, and runs `pip check`; top-level repair does not force-reinstall the dependency graph.
