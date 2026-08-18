# Windows Deployment Guide

## Audience And Result

This deployment path is for coworkers and interns using managed Windows computers where ArcGIS Pro is already installed. It requires neither administrator privileges nor a separate Python installation or IDE.

The normal workflow is:

1. Download and extract SimpleGeorefGUI.
2. Double-click `Run SimpleGeorefGUI.bat`.
3. Allow the first-run preparation to finish.
4. Use the same launcher on subsequent runs.

Each Windows account receives an independent environment. Two interns who use different accounts on the same physical computer do not share or modify one another's deployment.

## What The Launcher Does

The launcher performs these operations:

1. Finds ArcGIS Pro through the 64/32-bit machine or user registry views, with standard install locations as fallbacks.
2. Locates the installed `bin\Python\envs\arcgispro-py3` environment.
3. Confirms that the current user can write beneath LocalAppData.
4. Chooses a versioned destination such as `%LOCALAPPDATA%\ESRI\conda\envs\simple-georef-gui-pro36` for ArcGIS Pro 3.6.x.
5. Copies the installed environment with `robocopy`, recursively copying data, attributes, and timestamps but not source ACL/security descriptors. Junctions are excluded.
6. Runs the copied `python.exe` directly and verifies its executable, prefix, `site-packages`, and import behavior.
7. Applies `requirements-arcgis-pro.txt` plus the critical pins in `deployment\constraints-arcgis-pro.txt` with the copied interpreter's `python.exe -m pip`; a change to either file triggers a rebuild.
8. Logs relevant package versions before and after installation, runs `python -m pip check`, verifies the environment, and launches `simple_georef_gui.py` with the copied interpreter.

The installed environment at `C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3` (or the equivalent discovered install path) is a read-only template. The deployment does not activate it, install into it, alter its ACLs, change PATH, or request elevation.

## Dependencies

ArcGIS Pro is expected to supply these Esri-managed packages:

- NumPy and Pillow
- ArcPy
- ArcGIS API for Python
- GDAL / `osgeo`

The deployment-specific requirements are deliberately limited to:

- `pyproj` — required for normal application launch and CRS transformations
- `PyMuPDF>=1.24.3` / `pymupdf` — PDF input through the supported import name
- `pywebview==6.2.1` / `webview` — embedded map picker

The Map Picker's critical Windows dependency chain is constrained to `pythonnet==3.1.0`, `clr_loader==0.3.1`, and `proxy_tools==0.1.0`. Pythonnet 3.1.0 supplies a Windows wheel compatible with CPython 3.13. Native dependencies use wheels, including pyproj, PyMuPDF, pythonnet, cffi, and their compiled dependencies. `proxy_tools` is a small pure-Python package published only as a source distribution, so it is the sole package-specific source exception. This prevents native compilation while avoiding the resolver backtracking that previously selected pywebview 3.4.

Setup tests imports before installing. A missing distribution receives a normal targeted install with `--upgrade-strategy only-if-needed`, preserving compatible Esri packages. If a present top-level distribution has a broken import, only that distribution may be force-reinstalled with `--no-deps`; its satisfied dependency graph is not replaced. The deployment never uses `requirements-all.txt` against an ArcGIS environment.

The launcher reads the Python version from the discovered ArcGIS Pro runtime rather than assuming one version for every Pro release. SimpleGeorefGUI currently requires Python 3.10 or newer; an older ArcGIS Pro Python receives a readable upgrade message before any copy begins.

## Direct-Copy Relocation Safeguards

A conda environment is not universally relocatable. Scripts, metadata, or native packages can contain the original prefix; ArcPy also intentionally integrates with files in the installed ArcGIS Pro application.

The deployment does not perform a blanket text/binary prefix replacement, because that could corrupt Esri-managed packages. Instead it:

- copies directly to the final destination path;
- tests that `sys.executable`, `sys.prefix`, and Python's writable `site-packages` resolve under that destination;
- rejects an unexpected reference to the original template environment on `sys.path`;
- verifies Tkinter, NumPy, Pillow, ArcPy, ArcGIS API, and GDAL before installing add-ons;
- verifies the complete dependency set and runs `pip check` afterward;
- restores the prior per-user environment if replacement validation fails.

References from ArcPy into the ArcGIS Pro application installation are expected. A relocation failure stops setup and is recorded in the log; the original ArcGIS Pro environment is never changed as a workaround.

## First Run, Disk Space, And Network Access

The first run copies a full ArcGIS Pro Python environment, so it can take several minutes and require multiple gigabytes of LocalAppData disk space. Replacing an existing deployment temporarily requires space for both the prior copy and the new copy so setup can roll back safely.

If `pyproj`, `PyMuPDF>=1.24.3`, or pywebview is absent, pip downloads it from the package source allowed by the computer's configuration. The PyMuPDF minimum supplies the supported `pymupdf` import and avoids the deprecated `fitz` name. A restricted network can therefore limit first-run setup. `pyproj` is required for the GUI and its installation failure stops setup; PyMuPDF and pywebview are optional feature packages, so their failures are logged and reported without preventing the core application from opening. A new or changed `pip check` conflict stops the build and preserves the previous environment; an identical pre-existing Esri conflict is called out clearly in the log instead of being attributed to the add-ons.

No wheel binaries are committed in this implementation. The package-command builder supports an offline wheelhouse at `deployment\wheels\pyXY` when a future, version-tested wheel set and `WHEELHOUSE_READY` marker are provided. Wheel sets must match each ArcGIS Pro Python version; do not add a partial or untested wheelhouse.

## Logs And Failure Messages

Per-run logs are stored under:

```text
%LOCALAPPDATA%\SimpleGeorefGUI\logs\
```

They record the Windows user and machine, launcher version, ArcGIS Pro path/version/build, source and destination environments, Python version, write test, copy result, sanitized package output, before/after managed package versions, `pip check`, import checks, and launch command. Common URL credentials and token query parameters are redacted. Map Picker child processes create separate `map-picker-*.log` files in the same folder with runtime versions and tracebacks. The launcher and Map Picker logs do not record ArcGIS Online session/token data.

If LocalAppData logging itself is blocked, setup tries the user's temporary directory and reports the actual log path.

## ArcGIS Pro Upgrades

The environment contains `.simple-georef-gui-deployment.json` metadata. On launch, setup compares:

- metadata schema;
- ArcGIS Pro version and build;
- ArcGIS Pro install and source-environment paths;
- Python version;
- a fingerprint of `python.exe` and conda package records;
- a combined fingerprint of the ArcGIS Pro requirements and constraints files.

A material difference triggers one rebuild. Patch changes that alter the Python environment are detected through the source fingerprint even when an ArcGIS registry version is unchanged. Major/minor versions use distinct environment names (for example, `pro36` and `pro37`). An older major/minor environment is left unused rather than deleted automatically; support staff may remove that clearly named per-user folder after confirming rollback is unnecessary.

## Repair And Recovery

Close SimpleGeorefGUI, then double-click:

```text
Repair SimpleGeorefGUI Environment.bat
```

The repair takes an exclusive per-user lock, preserves the current managed environment temporarily, rebuilds from the currently installed ArcGIS Pro template, verifies it, and removes the prior copy only after success. If SimpleGeorefGUI or another setup is using the environment, repair refuses to run.

Equivalent advanced command:

```bat
"Run SimpleGeorefGUI.bat" --repair
```

`--reset-environment` is an equivalent command-line alias for scripted support workflows.

Deletion is restricted to environment names beginning with `simple-georef-gui-pro` directly beneath the current user's `%LOCALAPPDATA%\ESRI\conda\envs` directory. The ArcGIS Pro source environment is outside this scope and cannot be deleted by the helper.

## Diagnostic And Dry-Run Modes

Inspect the machine and current deployment without installing or launching:

```bat
"Run SimpleGeorefGUI.bat" --diagnose
```

Test pythonnet, CLR loading, the EdgeChromium backend, and the installed Microsoft WebView2 Runtime without ArcGIS Online or the real map configuration:

```bat
"Run SimpleGeorefGUI.bat" --diagnose-map-picker
```

This command prints the Python and focused package versions, reports CLR/backend imports and WebView2 registry detection, then opens a minimal local window. Close the window manually after confirming its test message appears. The command's `diagnose-map-picker-*.log` contains the traceback if initialization fails.

Preview discovery, naming, compatibility decisions, copy command, and potential package work without copying, installing, deleting, or launching:

```bat
"Run SimpleGeorefGUI.bat" --dry-run
```

Dry-run still creates a small, immediately removed write probe and a diagnostic log under LocalAppData.

For automated logic coverage, run `tests/test_windows_deployment.py` in the developer environment. Tests use temporary fake installations and mocks; they do not copy, install, delete, or launch ArcGIS Pro.

## Routine Launch Fast Path

When deployment metadata, the ArcGIS Pro/source fingerprint, the combined requirements fingerprint, and the copied interpreter relocation all remain current, a normal launch runs only launch-critical checks for Python, Tkinter, NumPy, Pillow, pyproj, PyMuPDF, and pywebview. Heavy ArcPy, ArcGIS API, and GDAL imports remain part of initial builds, repairs, `--diagnose`, and rebuilds after ArcGIS Pro or deployment changes. This preserves stale-environment detection while avoiding redundant heavyweight verification on every launch.

## Optional And ArcGIS-Specific Features

The verifier distinguishes dependencies required to open the GUI from optional feature dependencies. The application can already degrade gracefully when PyMuPDF, pywebview, GDAL, ArcPy, or ArcGIS API is unavailable, but the ArcGIS Pro deployment attempts to provide and verify the full intended feature set.

ArcPy-backed functions include File Geodatabase export and local Web Mercator tile-package generation. ArcGIS API and GDAL support hosted layer and vector/tile workflows. These workflows can also require ArcGIS licensing, organizational sign-in, network access, and publishing privileges after the application launches.
