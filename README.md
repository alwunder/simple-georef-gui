# SimpleGeorefGUI

SimpleGeorefGUI is a Python desktop application for georeferencing scanned map images and exporting geospatial outputs from a point-and-click Tkinter workflow.

## Purpose

Many scanned maps and legacy map images have no spatial reference metadata. This tool helps you:
- assign control points
- solve an affine georeferencing transform
- inspect residuals
- define an area of interest (AOI)
- export geospatial outputs

## Key Features

- Open image or PDF sources for georeferencing.
- Standard GCP workflow (least-squares affine from 3+ enabled GCPs).
- Synthetic workflow (single GCP + scale + azimuth).
- Interactive zoom/pan canvas with coordinate identify mode.
- AOI drawing and AOI-from-image-extent support.
- Save/load georeferencing session data (`.json`).
- TIFF export with compression options and optional world file / GeoTIFF tags.
- Vector AOI export to GeoJSON, KML/KMZ, Shapefile, GeoPackage, File GDB feature class, or ArcGIS Online hosted feature layer (dependency-dependent).

## Repository Layout

```text
simple_georef_gui.py      # application entry point
code/                     # main runtime package
code/assets/              # toolbar and UI icon assets
docs/                     # documentation and dependency audit notes
snippets/                 # legacy experiments and reference snippets (not runtime)
```

## Requirements And Dependencies

- Python 3.10+ recommended
- Tkinter-enabled Python installation
- Windows-focused workflow (best-supported environment)

Core dependencies (required):
- Pillow
- numpy
- pyproj
- PyMuPDF (`fitz`)

Optional dependencies (feature-specific):
- pywebview for embedded map picker window
- GDAL (`osgeo`) for most vector export backends
- arcgis for ArcGIS Online workflows
- arcpy for ArcGIS Pro / File Geodatabase workflows (environment-specific; not a normal pip dependency)

Install files:
- `requirements-core.txt`: core dependencies only
- `requirements-optional.txt`: optional pip-installable extras
- `requirements-all.txt`: combined core + pip-installable optional dependencies

See `docs/dependency_summary.md` for dependency audit details.

Environment gotcha:
- Some ArcGIS/Windows Python environments may require a compatible `cryptography` build (for example `43.0.1`) to avoid `_rust` DLL import errors in dependent packages.
- TIFF export can also fail when system-level LibTIFF tooling is missing or not discoverable on `PATH`; see **TIFF Export Prerequisites** below for details.

## Installation

1. Create and activate a virtual environment.

Windows:
```bash
python -m venv .venv
.venv\Scripts\activate
```

macOS/Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
```

2. Install dependencies.

Core only:
```bash
pip install -r requirements-core.txt
```

Core + optional:
```bash
pip install -r requirements-all.txt
```

## Optional Dependency Notes

- `pywebview`: used for embedded map picker/browser workflows.
- `arcgis`: used for ArcGIS Online sign-in and hosted feature layer workflows.
- `GDAL` (`osgeo`): used for vector export and dataset/layer inspection helpers.
- `arcpy`: intentionally excluded from requirements files; typically available only in ArcGIS Pro Python environments.

## TIFF Export Prerequisites

TIFF export may require external TIFF tooling beyond Python packages.

Important:
- TIFF/GeoTIFF support can depend on system-level LibTIFF binaries/libraries.
- Installing Python requirements may not be sufficient by itself in all environments.

Users may need:
- a working LibTIFF installation
- TIFF utilities available on `PATH`
- correct shared-library discovery for the runtime environment

Recommendation:
- If you do not need TIFF export immediately, validate core georeferencing workflows first, then enable TIFF export tooling.

Common symptom:
- the app launches normally, but TIFF export fails only at export time.

Troubleshooting steps for TIFF export:
1. Verify LibTIFF is installed.
2. Verify TIFF tools can run from a terminal in the same environment used to launch the app.
3. Verify the binary directory is on `PATH`.
4. Restart terminal/IDE after any `PATH` changes.
5. If prebuilt binaries are unavailable, build/install LibTIFF for your platform.

## Run The Application

From repository root:

```bash
python simple_georef_gui.py
```

## Basic Workflow

1. Open an image (or PDF if PyMuPDF is installed).
2. Set projection (EPSG) for map coordinates.
3. Build georeferencing:
   - Standard: add 3+ GCPs
   - Synthetic: add single GCP + scale + azimuth
4. Draw AOI (optional).
5. Export outputs:
   - georeferencing info JSON
   - world file / TIFF
   - vector AOI features

## Sample Workflows

1. Minimal world-file workflow:
   - Open image
   - Set projection
   - Add 3 GCPs
   - Export world file

2. Synthetic quick-start workflow:
   - Open image
   - Set projection
   - Measure scale bar
   - Add single GCP + azimuth
   - Save georeferencing info JSON

3. AOI export workflow:
   - Open image and georeference
   - Draw AOI polygon
   - Export vector features to GeoJSON

## Input And Output Expectations

Inputs:
- raster images (for example PNG/JPEG/TIFF)
- optional PDF input (requires PyMuPDF)
- user-entered GCP map coordinates
- optional file-name schema JSON for attribute mapping

Outputs:
- world file (`.wld`, `.tfw`, etc.)
- georeferencing session JSON
- TIFF exports (with optional GeoTIFF metadata)
- vector AOI exports (format-dependent)

## Configuration And User-Editable Settings

- `code/georef_map_picker_settings.json`: map picker defaults and settings.
- `code/map_picker_state.json`: local map picker state cache.
- File-name schema JSON files can be loaded at runtime from the Attributes menu.

## Troubleshooting

- Tkinter import errors: install a Python build that includes Tk.
- Optional feature fails but app launches: install dependencies for that specific feature.
- GDAL install issues: use an environment with compatible GDAL wheels or a GIS-managed Python distribution.
- ArcPy workflows: run in an ArcGIS Pro Python environment.
- TIFF export issues: verify required TIFF tooling/libraries in your environment and `PATH`.

More troubleshooting detail:
- Optional features are loaded lazily. This means the application can start successfully even when optional dependencies are missing, then fail only when those features are used.
- If `tkinter` import fails, use a Python distribution with Tk support enabled.
- If `arcpy` workflows fail, run inside the ArcGIS Pro-managed Python environment.
- If TIFF export fails but other workflows succeed, treat it as external TIFF tooling/configuration first, not core app startup failure.

## Known Limitations

- No automated test suite currently ships with this repository.
- Some export and ArcGIS features are environment-dependent and may not be available in generic Python environments.
- Georeferencing accuracy depends on input GCP quality and distribution.

## Manual Verification Checklist

Use [docs/manual_smoke_test.md](docs/manual_smoke_test.md) for release smoke testing.

## Screenshots

Repository screenshot placeholders (replace with actual captures for release docs):
- `docs/screenshots/main-window.png`
  ![Image showing main application interface with a loaded image, control points and table, and area of interest identified](docs/screenshots/main-window.png "Screenshot of SimpleGeorefGUI main window")
- `docs/screenshots/gcp-workflow.png`
  ![Image showing GCP workflow with a loaded image](docs/screenshots/gcp-workflow.png "Screenshot of SimpleGeorefGUI Add GCP dialog")
- `docs/screenshots/aoi-export.png`
  ![Image showing AOI export with a loaded image and AOI drawn](docs/screenshots/aoi-export.png "Screenshot of SimpleGeorefGUI Export dialog")

## Citation / Credit

If this tool supports published work, cite the repository URL, commit/tag used, and creator attribution:
- Author: Andrew L. Wunderlich
- Project: SimpleGeorefGUI

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
