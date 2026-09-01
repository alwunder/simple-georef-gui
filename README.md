# SimpleGeorefGUI

SimpleGeorefGUI is a point-and-click desktop tool for placing scanned maps, drawings, and other image files into real-world map coordinates. It is designed for users who need a lightweight georeferencing workflow without starting in a full GIS package.

Use it when you have an image or PDF with no usable spatial reference and you want to:

- add ground control points (GCPs),
- solve a georeferencing transform,
- review control point residuals and RMS error,
- draw an area of interest (AOI),
- export world files, TIFF copies, georeferencing session data, or vector AOI features,
- publish the georeferenced image as an ArcGIS Online hosted web tile layer,
- optionally use an ArcGIS Online or REST-service-based map picker to choose reference locations.

## Table of Contents

- [Who This Is For](#who-this-is-for)
- [What The App Can Do](#what-the-app-can-do)
- [Screenshots](#screenshots)
- [Quick Start](#quick-start)
- [Windows Deployment And Repair](#windows-deployment-and-repair)
- [First Georeferencing Tutorial](#first-georeferencing-tutorial)
- [Primer: How Georeferencing Works](#primer-how-georeferencing-works)
- [Understanding The GCP Table](#understanding-the-gcp-table)
- [Menu And Toolbar Reference](#menu-and-toolbar-reference)
- [Common Workflows](#common-workflows)
- [Carter Coordinate Input](#carter-coordinate-input)
- [Export Options](#export-options)
- [ArcGIS Online Web Tile Publishing](#arcgis-online-web-tile-publishing)
- [File-Name Schemas And Output Name Templates](#file-name-schemas-and-output-name-templates)
- [Map Picker](#map-picker)
- [ArcGIS Online Sign-In](#arcgis-online-sign-in)
- [Installation Details And Optional Dependencies](#installation-details-and-optional-dependencies)
- [Troubleshooting Quick Reference](#troubleshooting-quick-reference)
- [Known Limitations](#known-limitations)
- [Manual Verification / Release Smoke Test](#manual-verification--release-smoke-test)
- [Repository Layout](#repository-layout)
- [Citation / Credit](#citation--credit)
- [License](#license)

## Who This Is For

SimpleGeorefGUI is intended for:

- GIS users who need a focused georeferencing utility,
- archive, library, and map-collection staff working with scanned maps,
- geologists, historians, planners, researchers, and students who need map outlines or image footprints,
- beginners who want a guided workflow before moving into more advanced GIS software.

It is most useful when:

- your source material is an image or PDF,
- you know several real-world coordinates on the map,
- or you can estimate placement from one known point plus map scale and rotation.

## What The App Can Do

### Open source material

- Open raster images such as PNG, JPEG, and TIFF.
- Open PDF pages when PyMuPDF is installed.

### Georeference an image

- Use a standard GCP workflow with 3 or more enabled control points.
- Use a synthetic workflow with one known point, map scale, and azimuth.
- Convert Tennessee Carter coordinates to NAD27 reference-point coordinates in either workflow.
- View the GCP table to inspect point residuals and total RMS error.
- Save and reload georeferencing session data as JSON.

### Draw and export areas of interest

- Draw irregular AOI polygons.
- Draw rectangular AOIs.
- Draw orthogonal AOIs.
- Use the full image extent as an AOI.
- Export AOI polygons to supported vector formats.

### Export results

- Export world files.
- Save TIFF image copies.
- Export georeferencing session JSON.
- Export vector AOI features to GeoJSON, KML/KMZ, Shapefile, OGC GeoPackage, File Geodatabase feature class, or ArcGIS Online hosted feature layer when the required dependencies and services are available.
- Reproject a georeferenced image to Web Mercator, build an ArcGIS Online-scheme tile package, and publish it as an ArcGIS Online hosted web tile layer when ArcGIS Pro and ArcGIS Online dependencies are available.

## Screenshots

Repository screenshot placeholders (replace with actual captures for release docs):

- `docs/screenshots/main-window.png`

  ![Image showing main application interface with a loaded image, control points and table, and area of interest identified](docs/screenshots/main-window.png "Screenshot of SimpleGeorefGUI main window")

- `docs/screenshots/gcp-workflow.png`

  ![Image showing Add GCP dialog](docs/screenshots/gcp-workflow.png "Screenshot of SimpleGeorefGUI Add GCP dialog")

- `docs/screenshots/carter-input.png`

  ![Image showing Carter Coordinate input dialog](docs/screenshots/carter-input.png "Screenshot of SimpleGeorefGUI Carter Coordinate input dialog")

- `docs/screenshots/map-picker.png`

  ![Image showing Map window for choosing coordinates interactively](docs/screenshots/map-picker.png "Screenshot of SimpleGeorefGUI Map Picker dialog")

- `docs/screenshots/aoi-export.png`

  ![Image showing AOI export with a loaded image and AOI drawn](docs/screenshots/aoi-export.png "Screenshot of SimpleGeorefGUI Export dialog")

## Quick Start

### ArcGIS Pro users / normal coworkers

On a managed Windows computer, ArcGIS Pro is the only prerequisite. No IDE, separate Python installation, environment activation, administrator access, or PATH change is required.

1. Download and extract the SimpleGeorefGUI repository or release into a normal user-readable folder.
2. Double-click **`Run SimpleGeorefGUI.bat`**.
3. On the first launch, wait while the launcher prepares a private environment for the current Windows user. Detailed output is written to a diagnostic log rather than filling the screen.
4. On later launches, double-click the same launcher; it verifies the environment and opens the application.

The launcher copies ArcGIS Pro's default Python environment into `%LOCALAPPDATA%\ESRI\conda\envs\simple-georef-gui-proXX`, where `XX` is the ArcGIS Pro major/minor version (for example, `pro36`). It never installs packages into or changes ArcGIS Pro's original `arcgispro-py3` environment.

See [Windows Deployment And Repair](#windows-deployment-and-repair) and the full [Windows Deployment Guide](docs/windows_deployment.md) for first-run expectations, diagnostics, repair, and upgrade behavior.

### Developers / standalone Python users

Use Python 3.10 or newer with Tkinter support. The standalone workflow is best supported on Windows, but the core application can also run on macOS and Linux when required libraries are available.

Create and activate a virtual environment:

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

Install dependencies:

`pyproject.toml` is the authoritative source for project identity, Python
support, entry points, and portable dependencies. Most users should install
the project with its core dependencies:

```bash
pip install .
```

The existing requirements-file command remains available as a compatibility
workflow:

```bash
pip install -r requirements-core.txt
```

Install optional dependencies only for the capabilities you need:

```bash
pip install ".[map]"
pip install ".[arcgis-online]"
pip install ".[gdal]"
```

The legacy combined requirements file remains available for existing standalone
workflows:

```bash
pip install -r requirements-all.txt
```

See [Installation Details And Optional Dependencies](#installation-details-and-optional-dependencies) for feature-specific notes.

Run the application:

After a project install, the standardized launcher works from any working
directory:

```bash
simple-georef-gui
```

From the repository root:

```bash
python simple_georef_gui.py
```

### Try the basic workflow

1. Open an image with **File → Open Image...**.
2. Set the projection / EPSG code with **Georeference → Set Projection**.
3. Add at least 3 ground control points with **Georeference → Add Ground Control Point**.
4. Review residuals and RMS error in the GCP table.
5. Draw an AOI if needed.
6. Export a world file, TIFF image, georeferencing JSON, or vector AOI features.

## Windows Deployment And Repair

The Windows launcher discovers ArcGIS Pro from its registered or standard machine/per-user installation location, treats the installed `arcgispro-py3` environment as a read-only template, and makes a data-only copy without copying Program Files security descriptors. It verifies that the copied interpreter relocated to its LocalAppData path before installing anything.

ArcGIS Pro already supplies Esri-managed NumPy, Pillow, ArcPy, ArcGIS API for Python, and GDAL packages. The launcher installs the complete specifications from `requirements-arcgis-pro.txt` when it builds an environment, applies the focused Windows constraints in `deployment/constraints-arcgis-pro.txt`, and rebuilds when either file changes. Native packages remain wheel-only; the sole source exception is pure-Python `proxy_tools`, required by pywebview. Normal installs preserve already-compatible Esri dependencies, and a broken top-level add-on can be reinstalled without reinstalling its dependency graph. Routine launches use fast launch-critical checks and leave heavy ArcPy, ArcGIS API, and GDAL verification to builds, repairs, and diagnostics. The copied interpreter is invoked explicitly; users never activate the environment.

- Environment: `%LOCALAPPDATA%\ESRI\conda\envs\simple-georef-gui-proXX`
- Logs: `%LOCALAPPDATA%\SimpleGeorefGUI\logs\`
- Repair: double-click **`Repair SimpleGeorefGUI Environment.bat`**, after closing the application
- Diagnostics only: run `Run SimpleGeorefGUI.bat --diagnose`
- Map Picker backend test: run `Run SimpleGeorefGUI.bat --diagnose-map-picker`
- No-change preview: run `Run SimpleGeorefGUI.bat --dry-run`

Deployment metadata records the ArcGIS Pro version/build, source path and package fingerprint, Python version, deployment schema, and dependency state. A material ArcGIS Pro/Python change triggers a one-time rebuild for that Windows user. Different Windows accounts on the same computer receive independent environments and logs.

ArcPy, ArcGIS API, and GDAL remain feature dependencies for File Geodatabase, hosted layer, and local tile-package workflows. A missing optional feature dependency is reported separately from the dependencies required to open the GUI.

## First Georeferencing Tutorial

### Step 1: Open an image

Use **File → Open Image...** to select the scanned map, drawing, image, or supported PDF page you want to georeference. After the image opens, use the zoom tools to inspect likely control point locations.

### Step 2: Set the projection / EPSG code

Use **Georeference → Set Projection** to choose the coordinate reference system (CRS) for the map coordinates you will enter. In beginner terms, the CRS tells the app what coordinate system your typed or picked map coordinates belong to.

Examples:

- `EPSG:4326` for longitude/latitude in decimal degrees,
- `EPSG:3857` for Web Mercator coordinates,
- a local StatePlane, UTM, or other projected CRS when your map coordinates are in feet or meters.

Projected coordinate systems with linear units such as meters or feet are usually easier for interpreting RMS error than degree-based systems.

### Step 3: Add ground control points

A ground control point is a link between a location on the image and the same location in real-world map coordinates. Good GCPs are clearly identifiable locations such as road intersections, survey markers, grid ticks, section corners, or other durable features.

For standard georeferencing:

- 3 enabled GCPs are the mathematical minimum for an affine transform.
- 4 or more points are usually better because they provide redundancy and make errors easier to detect.
- Points should be spread across the image instead of clustered in one corner.
- Avoid fuzzy, interpreted, or changed features when better control points are available.

### Step 4: Review residuals and RMS error

Use **Georeference → Toggle GCP Table** to show the control point table. The table helps you evaluate the current fit and identify points that may have mistyped coordinates or poor placement. See [Understanding The GCP Table](#understanding-the-gcp-table) for more detail.

### Step 5: Draw an area of interest

AOIs are optional polygons that can be exported as vector features. You can draw a custom polygon, rectangle, orthogonal polygon, or use the full image extent.

### Step 6: Export results

Choose the export type that matches your next step:

- use a world file if another GIS package will place the image from a sidecar transform file,
- use georeferencing JSON if you want to reopen the session in SimpleGeorefGUI,
- use vector export if you need AOI polygons,
- use TIFF export if you need a TIFF copy of the source image.

## Primer: How Georeferencing Works

SimpleGeorefGUI estimates an affine transform that converts image pixel coordinates into map coordinates.

In plain language, the transform estimates how to:

- move the image,
- scale the image,
- rotate the image,
- and account for simple skew or shear.

A simplified affine transform looks like this:

```text
map_x = A * pixel_x + B * pixel_y + C
map_y = D * pixel_x + E * pixel_y + F
```

The app solves those values from your enabled GCPs. In the standard workflow, 3 enabled GCPs are required because the transform has six unknown values. Additional enabled GCPs allow a least-squares solution, which means the app finds the best overall fit across all enabled points rather than forcing every point to fit perfectly.

An affine transform is useful for scanned maps that mainly need translation, scale, rotation, and minor skew correction. It cannot fully correct rubber-sheet distortion, torn paper, severe lens distortion, or maps where different parts of the image need different local corrections.

## Understanding The GCP Table

The GCP table is where you review the control points used to solve the transform.

### Enabled and disabled points

Enabled points are included in the transform calculation. Disabled points can be kept in the table for reference without affecting the current solution. This is useful when testing whether a suspicious point is hurting the fit.

### Residuals

A residual is the difference between:

- the real-world coordinate you entered or picked for a GCP,
- and the coordinate predicted by the current affine transform for that same image pixel.

A large residual may mean the image click was slightly off, the map coordinate was mistyped, the point is not as reliable as expected, or the scanned map has local distortion.

### RMS error

RMS means root mean square. It summarizes the overall residual size for the enabled GCPs.

Lower is generally better, but RMS error must be interpreted in the coordinate units of the selected CRS:

- In a meter-based CRS, an RMS of `5` means about 5 map units, usually meters.
- In a foot-based CRS, an RMS of `5` means about 5 feet.
- In a degree-based CRS, values are degrees and are harder to interpret directly.

A low RMS is not a guarantee that the whole image is perfectly georeferenced. It mainly tells you how well the enabled GCPs fit the chosen affine model. Accuracy is usually strongest near well-distributed control points and weaker far outside the area bounded by those points.

### If RMS error looks too high

Try the following:

1. Check for transposed, missing, or mistyped coordinates.
2. Confirm that each image click and map coordinate refer to the same physical feature.
3. Disable one suspect point and see whether the fit improves.
4. Add more points near image corners or under-controlled areas.
5. Avoid using all points along one line or in one small part of the image.
6. Confirm that the selected EPSG code uses the units and coordinate order you expect.

## Menu And Toolbar Reference

### File menu

| Menu item | What it does | When to use it |
| --- | --- | --- |
| **Open Image...** | Opens an image or supported PDF. | Start a new georeferencing session. |
| **Save As TIFF Image...** | Saves the current image as a TIFF copy. | Create a TIFF output from the opened source. |
| **Export World File...** | Writes a world file for the current georeferencing transform. | Use another GIS application to place the image from a sidecar transform file. |
| **Export Vector Features...** | Exports AOI polygons or image extent features. | Save drawn areas for GIS use. |
| **Publish Web Tile Layer to ArcGIS Online...** | Reprojects the image to Web Mercator, builds a TPKX cache, and publishes a new or replaces an existing hosted tile layer. | Share or update the georeferenced image as fast web map tiles. |
| **ArcGIS Online Sign Out** | Clears the current ArcGIS Online session and local token cache. | Switch accounts or remove saved access. |
| **Exit** | Closes the application. | End the session. |

### View menu

| Menu item | What it does |
| --- | --- |
| **Zoom to Full Extent** | Fits the full image in the display. |
| **Zoom 1:1 Resolution** | Shows image pixels at a 1:1 screen-to-image view centered on the current view. |
| **Zoom In** | Zooms in. |
| **Zoom Out** | Zooms out. |

### Georeference menu

| Menu item | What it does |
| --- | --- |
| **Set Projection** | Sets the EPSG coordinate reference system for map coordinates. |
| **Toggle GCP Table** | Shows or hides the ground control point table. |
| **Measure Image Scale** | Measures a scale bar or known distance for the synthetic workflow. |
| **Add Single GCP / Azimuth** | Adds one known point and azimuth line for the synthetic workflow. |
| **Add Ground Control Point** | Adds a standard GCP with image and map coordinates. |
| **Draw Irregular Area of Interest** | Draws a custom multi-point AOI polygon. |
| **Draw Rectangular Area of Interest** | Draws a rectangular AOI from corner clicks. |
| **Draw Orthogonal Area of Interest** | Draws an AOI with orthogonal segments; use Ctrl for a free-angle segment when prompted by the tool. |
| **Area of Interest from Image Extent** | Creates an AOI from the full transformed image footprint. |
| **Load Georeferencing Info...** | Loads a previously saved georeferencing JSON session. |
| **Save Georeferencing Info...** | Saves the current georeferencing session as JSON. |

### Attributes menu

| Menu item | What it does |
| --- | --- |
| **Load File Name Schema...** | Loads a schema used to decode structured source file names into attributes. |
| **Clear File Name Schema** | Removes the currently loaded file-name schema. |
| **Set Output File Name Templates...** | Configures output naming templates that can use schema-derived tags. |

### Toolbar buttons

The toolbar duplicates common menu actions for faster access. Hover over a toolbar button to see its tooltip. Common toolbar actions include open image, save TIFF, zoom tools, identify, set CRS, toggle the GCP table, measure scale, add standard or synthetic GCPs, draw AOIs, load/save georeferencing JSON, export a world file, and export vector features.

## Common Workflows

### Workflow A: Standard GCP georeferencing

Use this when you know 3 or more real-world coordinates on the map.

1. Open the image.
2. Set the CRS / EPSG code.
3. Add at least 3 GCPs.
4. Review residuals and RMS error.
5. Add, disable, or correct points as needed.
6. Save georeferencing JSON.
7. Export a world file, TIFF, or vector AOI features.

### Workflow B: Synthetic single-point / scale / azimuth georeferencing

Use this when you have one known point plus a known scale and map rotation direction.

1. Open the image.
2. Set the CRS / EPSG code.
3. Use **Measure Image Scale** to measure a known distance or scale bar.
4. Use **Add Single GCP / Azimuth** to place one known point and define orientation.
5. Review the result using identify or AOI tools.
6. Save georeferencing JSON or export outputs.

### Workflow C: AOI export

Use this when you need GIS polygons representing selected areas or the image footprint.

1. Open and georeference the image.
2. Draw an AOI or create one from the image extent.
3. Choose **File → Export Vector Features...**.
4. Select the output format and export location.
5. Add schema-derived attributes or append to compatible datasets when needed.

### Workflow D: Save and reload a project

Use **Georeference → Save Georeferencing Info...** to save the current session as JSON. Use **Georeference → Load Georeferencing Info...** to reopen that work later.

## Carter Coordinate Input

The coordinate-entry dialogs for both **Add Ground Control Point** and **Add Single GCP / Azimuth** include an **Enter Carter Coordinate...** button. Use it when a reference point is described with Tennessee Carter section, township, range, and footage from section lines.

1. Click the reference point on the source image.
2. In the Map Coordinates dialog, choose **Enter Carter Coordinate...**.
3. Enter the section, township, range, N-S footage and FSL/FNL reference, and E-W footage and FWL/FEL reference. Footage values are U.S. survey feet.
4. Choose **Use Coordinate**.
5. Review the populated coordinate before completing the Map Coordinates dialog.

Valid Carter input is converted to NAD27 geographic decimal degrees. The parent dialog places longitude in **X / Easting**, latitude in **Y / Northing**, and selects `EPSG:4267 - NAD27 (degrees)` as the input CRS. The normal reference-point workflow then transforms that NAD27 coordinate to the image CRS selected in SimpleGeorefGUI; using Carter input does not change the image CRS.

For example:

```text
Section 11, Township 2S, Range 47E
1750 feet FSL, 1900 feet FWL

NAD27 latitude:   36.3714736806
NAD27 longitude: -85.5935471530
```

The converter validates Tennessee Carter coverage, section number, township/range format, section-line direction, nonnegative footage, and whether footage remains within the calculated one-minute section dimensions. The most recent successful Carter fields are remembered for the current application session so nearby control points can be entered with fewer repeated values.

## Export Options

### Georeferencing session JSON

Use georeferencing JSON to save your SimpleGeorefGUI work and reopen it later. This is the best option for preserving an editable session with control points and related settings.

### World file

A world file is a small sidecar text file that stores the affine transform needed to place the image in map coordinates. World files are useful for GIS programs that can read image files plus matching transform files.

Important notes:

- A world file stores placement information, not usually the full CRS definition.
- The receiving GIS may also need to be told the correct CRS.
- World files are compact and portable, but they are not a complete project record.

### TIFF / GeoTIFF-related output

Use TIFF output when you need a TIFF copy of the source image. TIFF and GeoTIFF support can depend on Python packages and system-level TIFF tooling in some environments. If TIFF export fails while the rest of the app works, see [TIFF Export Notes](docs/tiff_export_notes.md).

### Vector AOI export

Use vector export when you need polygons representing a custom AOI or the transformed image extent.

Supported vector export formats include:

| Format | Best for | Notes |
| --- | --- | --- |
| GeoJSON | Simple sharing, web maps, lightweight GIS exchange | Easy to inspect and widely supported. |
| KML/KMZ | Google Earth-style viewing | Useful for quick visualization. |
| Shapefile | Older GIS workflows | Creates multiple sidecar files and has field-name limitations. |
| OGC GeoPackage | Modern single-file GIS exchange | Good default for desktop GIS users. |
| File Geodatabase feature class | ArcGIS Pro geodatabase workflows | Requires an ArcGIS/ArcPy-capable environment. |
| ArcGIS Online Hosted Feature Layer | Sharing AOIs to ArcGIS Online | Requires sign-in, permissions, and ArcGIS Online dependencies. |

## ArcGIS Online Web Tile Publishing

Use **File → Publish Web Tile Layer to ArcGIS Online...** to publish the current georeferenced image as a hosted raster tile layer. The workflow:

1. creates a temporary RGBA GeoTIFF from the current affine solution and source EPSG code,
2. reprojects it to WGS 1984 Web Mercator (Auxiliary Sphere), EPSG:3857, and converts the reprojection alpha edge to a raster NoData mask,
3. builds a local cache with the fixed **ArcGIS Online / Bing Maps / Google Maps** tiling scheme,
4. exports that cache as a Compact V2 `.tpkx` tile package,
5. uploads the package to the selected folder in the signed-in user's **My Content** and publishes it,
6. waits for ArcGIS Online's tile-cache job to finish,
7. either applies the selected sharing settings to a new layer or replaces a selected compatible production tile layer.

The dialog supports **Publish a new hosted tile layer** and **Replace an existing owned hosted tile layer** modes. Replacement verifies the target's tiling scheme and checks for active cache jobs before creating anything. After publishing the corrected cache under a unique update service name, the app waits for its ArcGIS Online cache job to finish and reuses that same update item if a short-lived service lock requires a retry. The production item ID, service URL, and sharing remain unchanged. ArcGIS creates a temporary archive during the swap; after success, the app moves that archive and the uploaded source tile package to the recycle bin so replacement does not leave staging content in My Content. Item-page metadata can optionally be replaced.

The dialog also collects the layer title, unique service name, summary, description, tags, cache level range, resampling method, destination folder, and applicable sharing choices. For new publications, the uploaded source tile package is retained by default and can optionally be deleted after the hosted cache finishes. For replacements, the package and temporary archive are moved to the recycle bin after success. Transparent NoData is retained in edge wedges introduced by reprojection, so the hosted tiles can overlay a basemap cleanly.

This workflow requires `arcgis`, GDAL (`osgeo`), and ArcPy from an ArcGIS Pro Python environment. The ArcGIS Online account must be part of an organization and have privileges to create content and publish hosted tile layers. Building high levels of detail can take significant time and disk space; ArcGIS Online storage and publishing may consume credits.

This tile-package publishing route intentionally creates a **Tile Package** source item, not a **Service Definition** item. A service definition is used by the alternate ArcGIS Pro workflow in which ArcGIS Online builds the cache. It is not required for the in-app replacement workflow.

For requirements, scale guidance, partial-failure behavior, and troubleshooting, see [ArcGIS Online Web Tile Publishing](docs/arcgis_online_tile_publish.md).

## File-Name Schemas And Output Name Templates

SimpleGeorefGUI can read information from structured source file names and use that information in exported feature attributes or output file names.

For example, if your scanned maps follow a naming pattern such as:

```text
COUNTY_QUAD_YEAR_MAPID.png
```

a schema can extract values such as county, quadrangle, year, and map ID. Those values can then be used as vector attributes or output name tags.

Basic process:

1. Choose **Attributes → Load File Name Schema...**.
2. Open an image whose name matches the schema.
3. Review or use the parsed attributes during export.
4. Choose **Attributes → Set Output File Name Templates...**.
5. Use schema tags in output templates, such as `<county>_<quad>_AOI`.

For a fuller explanation, examples, and troubleshooting, see [File-Name Schemas And Output Templates](docs/file_name_schema.md).

## Map Picker

The map picker lets you click a web map and send map coordinates back to SimpleGeorefGUI. Use it when you know the approximate location of your scanned map and want to pick reference coordinates from an online map.

How it works:

1. The app opens an embedded browser window.
2. The map picker loads the configured map source.
3. You click a location in the map picker.
4. The clicked map coordinate is returned to the georeferencing workflow.

The map picker can be configured for public ArcGIS Online web maps, private or organization ArcGIS Online web maps, or compatible public REST endpoints depending on your settings and access needs. Portal settings, OAuth sessions, and remembered map/window state are stored per Windows user under `%LOCALAPPDATA%\SimpleGeorefGUI\` (rather than in the installation directory). Existing source-adjacent files are imported on first use for compatibility. Map Picker failures create a redacted log under `%LOCALAPPDATA%\SimpleGeorefGUI\logs\`; the parent dialog reports that path without exposing ArcGIS tokens.

For configuration examples and details about custom maps or REST services, see [Map Picker Configuration](docs/map_picker.md).

## ArcGIS Online Sign-In

You only need to sign in to ArcGIS Online when:

- the map picker uses a private or organization-only ArcGIS Online web map,
- you export AOI features to an ArcGIS Online hosted feature layer,
- or you publish a georeferenced image as an ArcGIS Online hosted web tile layer.

The app supports:

- username/password sign-in for individual accounts,
- browser-based SSO sign-in for organizations that use OAuth 2.0.

For SSO, your organization must provide or configure an ArcGIS OAuth client ID. Token and refresh-token session data may be stored locally in `code/georef_arcgis_oauth_session.json`; do not share that file. Use **File → ArcGIS Online Sign Out** to clear the current ArcGIS session and local token cache.

For full OAuth, SSO, redirect URI, token cache, and troubleshooting details, see [ArcGIS Online Authentication](docs/arcgis_online_auth.md).

## Installation Details And Optional Dependencies

### Requirements

- Python 3.10 or newer.
- Tkinter-enabled Python installation.
- Windows-focused workflow is best supported.

For nontechnical Windows users with ArcGIS Pro, use `Run SimpleGeorefGUI.bat` instead of the standalone Python steps. See [Windows Deployment And Repair](#windows-deployment-and-repair).

### Core dependencies

Core dependencies are declared authoritatively in `pyproject.toml`:

- Pillow,
- numpy,
- pyproj,
- PyMuPDF 1.24.3 or newer (`pymupdf`). The deprecated `fitz` import is not used.

### Optional dependencies

Optional dependencies are declared authoritatively as the `map`,
`arcgis-online`, and `gdal` extras in `pyproject.toml`. The existing
`requirements-optional.txt` and `requirements-all.txt` files remain temporary
compatibility/convenience manifests and are not a second source of project
metadata truth.

Feature-specific optional dependencies include:

- `pywebview>=6,<7` for embedded map picker/browser workflows,
- GDAL (`osgeo`) for most vector export backends and transparent Web Mercator tile edges,
- `arcgis` for ArcGIS Online sign-in, hosted feature layer, and hosted tile layer workflows,
- `arcpy` for ArcGIS Pro / File Geodatabase workflows and local Web Mercator tile-package generation. ArcPy is intentionally not included in pip requirements because it is usually provided by ArcGIS Pro Python environments.

See [Dependency Summary](docs/dependency_summary.md) for dependency audit details.

`pywebview` is the application's direct map dependency. On Windows it selects
implementation dependencies such as `pythonnet`, `clr_loader`, and
`proxy_tools`; these are not direct application requirements. The ArcGIS Pro
deployment keeps its separately validated exact pins.

For Python Deployment Builder (PDB), `pyproject.toml` remains authoritative for
project and dependency metadata, while the committed `uv.lock` is authoritative
for reproducible dependency resolution. The lock is universal: it can contain
packages belonging to optional extras that a particular deployment does not
select. Package presence in `uv.lock` therefore does not mean that package is
installed by every PDB profile.

Existing Windows worktrees created before the repository's LF policy may retain
a clean-status CRLF copy of `uv.lock` after pulling the policy. Before PDB
release-candidate generation, compare the raw lock SHA-256 with the canonical
`3C146C776481D27A2F8E11B040D679A1F96F085F427E9823C7CAA7012ED548FD`.
Only a clean lock with the documented legacy CRLF hash may be rematerialized;
inspect its staged and unstaged changes first, then use the narrow Git-native
refresh documented in [Existing Windows checkouts](docs/modernization/phase-2-standalone-core-map-lock.md#existing-windows-checkouts).

The first tested standalone profile targets Windows x86_64 and Python 3.12. It
selects the portable core plus the `map` extra with `--extra map --no-dev`; it
does not select `arcgis`, GDAL, or ArcPy. This lock policy is specific to the
established PDB workflow and is not presented as a generic command for every
installation path.

The selected map graph includes `proxy-tools==0.1.0`, which PyPI publishes only
as a source distribution. End-user source builds remain prohibited: PDB keeps
`--no-build` and requires the externally reviewed
`proxy_tools-0.1.0-py3-none-any.whl` developer artifact. That wheel is not stored
in this repository. The existing ArcGIS Pro deployment remains a separate
vendor-environment workflow governed by its requirements and constraints below.

### ArcGIS Pro deployment dependencies

`requirements-arcgis-pro.txt` intentionally contains only packages not expected in ArcGIS Pro's default environment: `pyproj`, `PyMuPDF>=1.24.3`, and `pywebview==6.2.1`. The PyMuPDF minimum guarantees the supported `pymupdf` import is available without falling back to the deprecated `fitz` name. `deployment/constraints-arcgis-pro.txt` pins the critical Windows backend chain to `pythonnet==3.1.0`, `clr_loader==0.3.1`, and pure-Python `proxy_tools==0.1.0`. The combined fingerprint makes later requirement or constraint changes trigger a rebuild. Installations log relevant package versions before and after, then run `python -m pip check`. Do not run `requirements-all.txt` against ArcGIS Pro's installed environment.

The ArcGIS Pro manifest and constraints remain authoritative for that existing
vendor-environment deployment. ArcPy is vendor-provided and is intentionally
not declared as a pip dependency or project extra.

## Troubleshooting Quick Reference

| Problem | Likely cause | Where to look |
| --- | --- | --- |
| App will not start | Python, Tkinter, or core dependency issue | [Quick Start](#quick-start) and [Dependency Summary](docs/dependency_summary.md) |
| Windows first-run setup fails | ArcGIS Pro discovery, LocalAppData policy, disk space, environment relocation, or package download issue | `%LOCALAPPDATA%\SimpleGeorefGUI\logs\` and [Windows Deployment Guide](docs/windows_deployment.md) |
| PDF will not open | PyMuPDF or PDF compatibility issue | [Dependency Summary](docs/dependency_summary.md) |
| Vector export fails | GDAL, ArcPy, or service dependency unavailable | [Export Options](#export-options) |
| TIFF export fails | TIFF/LibTIFF environment issue | [TIFF Export Notes](docs/tiff_export_notes.md) |
| AGOL sign-in fails | OAuth, client ID, portal, permissions, or token issue | [ArcGIS Online Authentication](docs/arcgis_online_auth.md) |
| AGOL emits `InsecureRequestWarning` | Outdated bulk-search path or an untrusted organizational TLS inspection certificate | [ArcGIS Online Authentication](docs/arcgis_online_auth.md) |
| AGOL web tile publishing fails | ArcPy runtime/license, publishing privilege, duplicate service name, cache size, upload, or sharing issue | [ArcGIS Online Web Tile Publishing](docs/arcgis_online_tile_publish.md) |
| Map picker does not load | pywebview, map settings, web map access, or service issue | [Map Picker Configuration](docs/map_picker.md) |

## Known Limitations

- The automated suite focuses on non-GUI helpers; full Tkinter and authenticated ArcGIS workflows still require manual smoke testing.
- Some export and ArcGIS features are environment-dependent and may not be available in generic Python environments.
- Georeferencing accuracy depends on input GCP quality, coordinate quality, map distortion, and GCP distribution.
- Carter conversion is limited to the supported Tennessee Carter coverage encoded by the bundled converter.

## Manual Verification / Release Smoke Test

Use [docs/manual_smoke_test.md](docs/manual_smoke_test.md) for release smoke testing.

## Repository Layout

```text
simple_georef_gui.py      # application entry point
Run SimpleGeorefGUI.bat   # normal Windows launcher
Repair SimpleGeorefGUI Environment.bat # per-user environment repair
deployment/               # ArcGIS Pro-backed setup and verification helpers
code/                     # main runtime package
code/georef_carter_dialog.py      # Carter coordinate entry dialog
code/tn_cc_converter_module.py    # Carter/NAD27 conversion calculations
code/assets/              # toolbar and UI icon assets
docs/                     # documentation and dependency audit notes
snippets/                 # legacy experiments and reference snippets (not runtime)
```

## Citation / Credit

This software was developed in part to fulfill requirements of two cooperative agreements with the USGS National Geological and Geophysical Data Preservation Program (NGGDPP) in FY 2024 and FY 2025 under award numbers XXXX and YYYY. While not a part of any of the specified deliverables, it is the intention of the author to make the source code and project available to the public to use and modify the application to suit their purposes. The partial support of the USGS in this endeavor is greatly appreciated.

The original version of the basic code was cobbled together from various sources on the internet including StackExchange, Esri Developer pages, the TkDocs site, among others. Since early 2026, this software and the repository are being developed and managed with the help of OpenAI's ChatGPT Codex.

If this tool supports published work, cite the repository URL, commit/tag used, and creator attribution:

- Author: Andrew L. Wunderlich
- Project: SimpleGeorefGUI

## License

This project is licensed under the Creative Commons CC0-1.0 license. See [LICENSE](LICENSE).
