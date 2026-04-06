# SimpleGeorefGUI

A simple GUI for georeferencing scanned maps and creating footprint outputs.

## Overview

SimpleGeorefGUI is a desktop Python application for working with scanned map images in a georeferencing workflow. The main application code lives in the `code/` folder, and the repository entry point is:

```bash
python simple_georef_gui.py
```

## Repository Structure

```text
simple_georef_gui.py   # application entry point
code/                  # main application package
snippets/              # experiments and utility snippets; not required for main app
docs/                  # development notes and reference materials
```

For dependency and installation purposes, the main runtime should be considered the files in the `code/` package plus `simple_georef_gui.py`.

## Requirements

- Python 3.10 or newer is recommended
- `tkinter` support must be available in your Python installation
- A virtual environment is strongly recommended
- `cryptography` must be version 43.0.1 (or lower(?); prevents _rust DLL errors)

## Installation

### 1. Create and activate a virtual environment

Windows:

```bash
python -m venv .venv
.venv\Scripts\activate
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install core dependencies

```bash
pip install -r requirements-core.txt
```

Core dependencies:

- Pillow
- numpy
- pyproj
- PyMuPDF

### 3. Install optional dependencies as needed

If you need optional features such as map picker integration, ArcGIS Online support, or GDAL-based export support, install:

```bash
pip install -r requirements-optional.txt
```

If you want the combined pip-installable dependency set in one step, use:

```bash
pip install -r requirements-all.txt
```

## Optional Dependency Notes

### `pywebview`
Used for the embedded map picker / browser-based map interaction.

### `arcgis`
Used for ArcGIS Online related functionality.

### `GDAL`
Used for GIS export and related geospatial data handling.

### `arcpy`
`arcpy` is environment-specific and is **not** included in the requirements files. In most cases it is only available inside an ArcGIS Pro Python environment and should not be treated like a normal `pip` dependency.

## TIFF Export Prerequisites

### Important
TIFF export may require the **LibTIFF** open-source software distribution to be installed on the system, including the relevant command-line TIFF utilities and/or shared libraries, and those binaries may need to be available through the system `PATH`.

This requirement is **separate from Python package installation**.

Depending on the user’s operating system and Python environment, installing the Python requirements alone may **not** be enough to enable TIFF export.

### What users may need

Users may need all of the following:

- A working installation of **LibTIFF**
- Access to the LibTIFF command-line binaries from the system `PATH`
- In some environments, the underlying TIFF shared libraries properly installed and discoverable by the OS

### Why this matters

When this application was originally developed, LibTIFF binaries were not always easy to obtain as precompiled downloads. In some cases, getting TIFF export working required:

- installing a C/C++ compiler
- installing `make` or another build tool
- downloading the LibTIFF source code
- compiling the binaries manually
- adding the resulting binary folder to the system `PATH`

Because of this, **TIFF export setup may be significantly more difficult than the Python dependency setup**, especially for users without a development toolchain already installed.

### Recommendation for users

If you do not specifically need TIFF export, start by using the application without that feature first.

If you do need TIFF export:

1. Confirm that LibTIFF is installed on your machine.
2. Confirm that any required TIFF command-line tools can be run from a terminal or command prompt.
3. Confirm that the folder containing those tools is included in your system `PATH`.
4. Restart your terminal, IDE, or Python session after making `PATH` changes.

### Common symptom

A user may be able to launch the application successfully but still encounter failures only when attempting TIFF export. This usually indicates that the Python environment is working, but the required external TIFF tooling is not installed or not visible through the system `PATH`.

### Troubleshooting hints

If TIFF export is not working:

- verify that LibTIFF is actually installed
- verify that the TIFF binaries can be called directly from the command line
- verify that the correct binary directory is in `PATH`
- verify that the application is being launched from the same environment where those tools are available
- if precompiled binaries are not available for your platform, be prepared to build LibTIFF from source

## Running the Application

From the repository root:

```bash
python simple_georef_gui.py
```

## Troubleshooting

### `tkinter` issues
`tkinter` is part of the Python standard library, but some Python installs do not include GUI support by default. If the application fails immediately with a `tkinter` import error, install a Python distribution that includes Tk support.

### Optional features fail only when selected
Some optional GIS and ArcGIS-related dependencies are loaded only when those features are used. This means the application may launch successfully even if an optional dependency is missing, but a specific workflow can still fail when that feature is selected.

### `GDAL` install problems
`GDAL` can be difficult to install depending on platform. If installation fails, consider using a Python environment manager or GIS-focused environment that already provides compatible GDAL builds.

### `arcpy` availability
If a workflow requires `arcpy`, run the application from a Python environment associated with ArcGIS Pro.

## Dependency Summary

### Core runtime dependencies
- Pillow
- numpy
- pyproj
- PyMuPDF

### Optional dependencies
- pywebview
- arcgis
- GDAL
- arcpy (environment-specific)

## Notes for Contributors and Users

- The `code/` folder should be treated as the main application package.
- Files in `snippets/` and legacy or experimental materials should not be used to determine the main application dependency set.
- If sharing this project with other users, provide the requirements files and make sure TIFF/LibTIFF prerequisites are called out clearly.
