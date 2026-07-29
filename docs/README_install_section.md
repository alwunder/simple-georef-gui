## Installation

### Requirements
- Python 3.10 or newer recommended
- A Python environment with `tkinter` available
- Windows is the most likely target environment for ArcGIS-related optional features

### Core installation
The core application depends on:
- `Pillow`
- `numpy`
- `pyproj`

Install the core dependencies with:

```bash
pip install -r requirements-core.txt
```

This setup is the best starting point for most users and should support the main GUI and georeferencing workflow.

### Optional dependencies
Some features rely on additional packages that are not required for every installation.

Install optional pip-based extras with:

```bash
pip install -r requirements-optional.txt
```

Or install everything that is pip-installable with:

```bash
pip install -r requirements-all.txt
```

Optional packages currently used by the project include:
- `pywebview` for the embedded map picker
- `arcgis` for ArcGIS Online integration, including hosted tile publishing
- `GDAL` for GIS export, layer handling, and transparent edge masking during hosted tile publishing

### ArcPy note
`arcpy` is not included in the requirements files because it is normally provided by the ArcGIS Pro Python environment and is not typically installed with `pip`.

If you need ArcPy-backed functionality, including local Web Mercator TPKX creation for ArcGIS Online hosted tile publishing, run the project from the Python environment that ships with ArcGIS Pro, or another environment where `arcpy` is already available.

### Tkinter note
`tkinter` is part of the Python standard library, but it is not always included in every Python installation by default. If the GUI does not launch, confirm that your Python installation includes `tkinter`.

### Installing from scratch
A typical clean setup looks like this:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements-core.txt
```

If you need optional GIS or web-mapping features, then add:

```bash
pip install -r requirements-optional.txt
```

### Running the application
After installing dependencies, launch the main application with:

```bash
python main.py
```

### Troubleshooting
If the application runs on one machine but fails on another, the most likely causes are:
- missing optional packages such as `pywebview`, `arcgis`, or `GDAL`
- missing `tkinter` support in the local Python installation
- attempting to use ArcPy-dependent features outside an ArcGIS Pro Python environment

When sharing the project with others, start with `requirements-core.txt` unless they specifically need the optional GIS integrations.
