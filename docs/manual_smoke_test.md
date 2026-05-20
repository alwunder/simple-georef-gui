# Manual Smoke Test Checklist

Use this checklist when validating changes for release builds when no automated tests are available.

## Environment Preparation

1. Create and activate a virtual environment.
2. Install dependencies:
   - minimum: `pip install -r requirements-core.txt`
   - optional workflows: `pip install -r requirements-all.txt`
3. Launch from repository root:
   - `python simple_georef_gui.py`

## Core Launch And UI Checks

1. App window opens without traceback.
2. Toolbar icons render.
3. Menus open and actions are clickable.
4. Status text appears at bottom of the window.

## Image Load And Navigation

1. Open a sample raster image via `File -> Open Image...`.
2. Verify image appears in main canvas.
3. Verify thumbnail appears and viewport rectangle updates while panning/zooming.
4. Verify `Zoom In`, `Zoom Out`, `Zoom 1:1`, and `Full Extent` actions work.

## Standard GCP Workflow

1. Set projection via `Georeference -> Set Projection`.
2. Add at least 3 GCPs using `Add Ground Control Point`.
3. Open GCP table and verify rows, enable toggles, and residual metrics update.
4. Confirm affine matrix and translation vector appear in Georeferencing panel.

## Synthetic Workflow

1. Measure image scale (`Georeference -> Measure Image Scale`).
2. Add single GCP + azimuth (`Georeference -> Add Single GCP / Azimuth`).
3. Confirm synthetic method appears and affine solution updates.

## AOI Workflow

1. Draw AOI with 3+ points.
2. Confirm AOI polygon displays.
3. Toggle AOI visibility and verify canvas state changes.

## Export Workflow

1. Save georeferencing info JSON (`Georeference -> Save Georeferencing Info...`).
2. Load the saved JSON and confirm state restores (`Georeference -> Load Georeferencing Info...`).
3. Export world file (`File -> Export World File...`) and confirm output file exists.
4. Export vector features (`File -> Export Vector Features...`) to GeoJSON when GDAL is available.
5. Save TIFF (`File -> Save As TIFF Image...`) and verify output file creation.

## Optional Feature Checks

Run only when dependencies are installed:

- PDF open (PyMuPDF)
- Embedded map picker (pywebview)
- ArcGIS Online login/export (arcgis)
- ArcGIS Online browser SSO login (configure `oauth_client_id` in `code/georef_portal_settings.json`)
- ArcGIS Online browser SSO callback capture using a loopback `oauth_redirect_uri` (when redirect URI is registered in AGOL)
- ArcGIS Online browser SSO cache restore (`code/georef_arcgis_oauth_session.json` restores sign-in on restart)
- ArcGIS Online direct sign-in token restore on restart (when token is still valid)
- ArcGIS Online sign-out clears active session and local token cache
- File Geodatabase and ArcPy workflows (arcpy in ArcGIS Pro environment)

## Pass Criteria

- No unhandled exceptions in normal workflows.
- Existing core workflows remain functional.
- Output files are created with expected formats and load in downstream tools.
