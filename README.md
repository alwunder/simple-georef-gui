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
- AOI drawing support for freeform polygon, rectangular, orthogonal, and image-extent workflows.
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

### Core dependencies (required):
- Pillow
- numpy
- pyproj
- PyMuPDF (`fitz`)

### Optional dependencies (feature-specific):
- pywebview for embedded map picker window
- GDAL (`osgeo`) for most vector export backends
- arcgis for ArcGIS Online workflows
- arcpy for ArcGIS Pro / File Geodatabase workflows (environment-specific; not a normal pip dependency)

### Install files:
- `requirements-core.txt`: core dependencies only
- `requirements-optional.txt`: optional pip-installable extras
- `requirements-all.txt`: combined core + pip-installable optional dependencies

See `docs/dependency_summary.md` for dependency audit details.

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

### Important:
- TIFF/GeoTIFF support can depend on system-level LibTIFF binaries/libraries.
- Installing Python requirements may not be sufficient by itself in all environments.

### Users may need:
- a working LibTIFF installation
- TIFF utilities available on `PATH`
- correct shared-library discovery for the runtime environment

### Recommendation:
- If you do not need TIFF export immediately, validate core georeferencing workflows first, then enable TIFF export tooling.

### Common symptom:
- the app launches normally, but TIFF export fails only at export time.

### Troubleshooting steps for TIFF export:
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
   - Draw AOI (polygon, rectangular, or orthogonal)
   - Export vector features to GeoJSON

## Input And Output Expectations

### Inputs:
- raster images (for example PNG/JPEG/TIFF)
- optional PDF input (requires PyMuPDF)
- user-entered GCP map coordinates
- optional file-name schema JSON for attribute mapping

### Outputs:
- world file (`.wld`, `.tfw`, etc.)
- georeferencing session JSON
- TIFF exports (with optional GeoTIFF metadata)
- vector AOI exports (format-dependent)

## Configuration And User-Editable Settings

- `code/georef_portal_settings.json`: ArcGIS/portal defaults and map picker settings. See **AGOL Support** below for more details.
- `code/georef_map_picker_state.json`: local map picker state cache. Stores the parameters used to launch the map picker and "remember" the previous state, including the base map, location, extent, and layer visibility.
- `code/georef_arcgis_oauth_session.json`: local ArcGIS OAuth token cache for browser/direct sign-in session restore.
- File-name schema JSON files can be loaded at runtime from the Attributes menu. These allow parsing of the input file name into key: value pairs that can be used to populate feature attributes on export. 
- When a file-name schema is loaded, `Attributes -> Set Output File Name Templates...` can be used to build output names with schema tags (for example `<attr1>_<attr5>_AOI_<attr2>`) for georeferencing JSON, vector export, and world file dialogs.

## AGOL Support
If using a custom, non-public AGOL map for the map location picker or if the AGOL hosted feature layer option is used in the export dialog, signing in to ArcGIS Online is required.

The application handles both direct credential (single-user) sign-in as well as organizational accounts that utilize an SSO OAuth 2.0/browser-based authentication through your org’s SSO controls.

Once authenticated, the same token can be used for both the map location picker and the export dialog. Tokens issued via single-user and SSO sign-in are stored in `code/georef_arcgis_oauth_session.json` and are typically valid for two weeks.

When the AGOL export to hosted feature layer option is used, a search targets *all* editable feature content, including content shared via group membership, and is not restricted only to layers owned by the signed-in user.

### Map Picker Settings
The map picker dialog uses the following variables (stored in `code/georef_portal_settings.json`) to support using an AGOL web map for picking map reference points:
- `portal_url` (can be an organizational or public portal URL)
- `username` (stored here for repeated single-user AGOL sign-in; not required for public AGOL or HTTPS REST endpoint maps)
- `webmap_id` (required for AGOL maps)
- `oauth_client_id` (required for browser/SSO sign-in to AGOL, see **SSO method** section below)
- `oauth_client_secret` (not required for browser/SSO sign-in; may be required for access to certain AGOL features)
- `oauth_redirect_uri` (required to dynamically collect the auth token and must be defined in the AGOL OAuth item settings; this app uses http://127.0.0.1:8765/oauth/callback)
- `oauth_expiration_minutes` (20160 = 2 weeks)
- `_alt_id` (optional fallback for AGOL if `webmap_id` is not available; point this to a known public `webmap_id`)

Setting the map location picker portal URL to a public REST endpoint precludes the use of all other settings. If using a public AGOL webmap ID, no login or tokens are required.

If you are using a private or organizational AGOL webmap to drive the map location picker, you will need AGOL credentials to obtain authorization to use the service.

### Explanation of supported sign-in methods
The AGOL sign-in dialog provides two paths:
- `Sign In` for individual username/password accounts
- `Single Sign-On (via Browser)` for SSO authenticated organizational accounts

To use SSO, the `oauth_client_id` variable *must* be populated with a valid ArcGIS Online OAuth 2.0 app client ID.

#### Username/password method:
- The app directly asks for portal_url, username, and password.
- A call is made to the ArcGIS API as `GIS(portal_url, username, password)`.
- Authentication is handled as a direct credential login from the app itself.
- The returned token is stored in `code/georef_arcgis_oauth_session.json` and can be used as long as it remains valid.
- Works for single-user AGOL accounts only.

#### SSO method (via browser/OAuth):
- The app requires a `portal_url` and `oauth_client_id` (an OAuth 2.0 Credential created in AGOL; see [Introduction to user authentication](https://developers.arcgis.com/documentation/security-and-authentication/user-authentication/) on the Esri Developer website).
- If `oauth_redirect_uri` is a registered loopback (callback) URL in the AGOL OAuth 2.0 item settings (for example `http://127.0.0.1:8765/oauth/callback`) the app uses the loopback to capture the authorization response automatically.
- A browser window is opened and sign-in happens through your organization’s identity provider (SSO/MFA/conditional access).
- If the browser does not launch, the dialog includes a `Copy Sign-In URL` button so the URL can be opened manually.
- After sign-in, OAuth returns an authorization code, and the app exchanges that for an authentication token using PKCE.
- No password is typed into this app; identity policy is enforced by your org’s SSO system.

#### Authentication handling and persistence:
- After either method succeeds, the app stores an authenticated GIS session token.
- The token is used by the map location picker (if targeting a non-public AGOL webmap ID) and ArcGIS Online hosted feature layer export workflows.
- Access tokens are short-lived (often ~30 minutes); the app uses refresh tokens and refresh-token exchange when available to keep browser sign-in sessions active.
- On later launches, the app attempts to restore sign-in from the local cache until refresh token expiration.
- For direct username/password sign-in, the current access token is also cached and reused on restart while valid.
- Use `File -> ArcGIS Online Sign Out` to clear the current ArcGIS session and local token cache to switch accounts or for security purposes.

#### SSO configuration:
- `oauth_client_secret` is optional. For desktop/native-style sign-in using authorization code + PKCE, a client secret is typically not required.
- `oauth_redirect_uri` defaults to `urn:ietf:wg:oauth:2.0:oob` if left blank. For automatic callback capture, set this to a registered loopback redirect URL.
- `oauth_expiration_minutes` defaults to `20160` (two weeks).
- For SSO sign-in, OAuth refresh-token session data is stored in `code/georef_arcgis_oauth_session.json`.

## Troubleshooting

### Common issues:
- Tkinter import errors: install a Python build that includes Tk.
- An optional feature fails, but the app launches: Optional features are loaded lazily. This means the application can start successfully even when optional dependencies are missing, then fail only when those features are used.
- GDAL install issues: use an environment with compatible GDAL wheels or a GIS-managed Python distribution.
- ArcPy workflows: ArcPy workflows require a licensed installation of ArcGIS.
- TIFF export issues: verify required TIFF tooling/libraries in your environment and `PATH`.
- Export to ArcGIS Online hosted features requires a valid ArcGIS Online account and OAuth client ID in `code/georef_portal_settings.json`. A client secret is optional for PKCE-based user sign-in.

### Environment issues:
- Some ArcGIS/Windows Python environments may require a compatible `cryptography` build (for example `43.0.1`) to avoid `_rust` DLL import errors in dependent packages.
- TIFF export can also fail when system-level LibTIFF tooling is missing or not discoverable on `PATH`; see **TIFF Export Prerequisites** section for details.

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

This software was developed in part to fulfill requirements of two cooperative agreements with the USGS National Geological and Geophysical Data Preservation Program (NGGDPP) in FY 2024 and FY 2025 under award numbers XXXX and YYYY. While not a part of any of the specified deliverables, it is the intention of the author to make the source code and project available to the public to use and modify the application to suit their purposes. The partial support of the USGS in this endeavor is greatly appreciated.

The original version of the basic code was cobbled together from various sources on the internet including StackExchange, Esri Developer pages, the TkDocs site, among others. Since early 2026, this software and the repository are being developed and managed with the help of OpenAI's ChatGPT Codex.

If this tool supports published work, cite the repository URL, commit/tag used, and creator attribution:
- Author: Andrew L. Wunderlich
- Project: SimpleGeorefGUI

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
