# Manual Smoke Test Checklist

Use this checklist when validating changes for release builds when no automated tests are available.

## Windows ArcGIS Pro Deployment Checks

Before application smoke testing on a supported Windows machine:

1. Run `Run SimpleGeorefGUI.bat --dry-run` and confirm it reports the discovered ArcGIS Pro install, Python version, per-user `proXX` destination, diagnostic log, data-only `robocopy` command, and missing-only package plan without creating or deleting an environment.
2. Run `Run SimpleGeorefGUI.bat --diagnose` and confirm the LocalAppData write test and current/stale environment result are readable.
3. On a disposable test account or after intentionally requesting repair, run `Repair SimpleGeorefGUI Environment.bat`; confirm the source `arcgispro-py3` timestamps/content are unchanged and the destination is under that account's LocalAppData.
4. Confirm the launcher prints no `The filename, directory name, or volume label syntax is incorrect.` messages before ArcGIS Pro discovery.
5. Confirm the package log resolves `pywebview==6.2.1`, `pythonnet==3.1.0`, and `clr_loader==0.3.1` without backtracking through old pywebview releases. Confirm `proxy_tools==0.1.0` is the only source-built runtime dependency and native packages come from wheels.
6. Confirm before/after package snapshots do not replace compatible Esri `certifi`, `cffi`, or `pycparser`, and confirm `pip check` succeeds or clearly identifies an unchanged pre-existing issue.
7. Confirm the environment report distinguishes launch dependencies, optional dependencies, and ArcGIS Pro dependencies and ends with `Environment ready.` when complete.
8. Run `Run SimpleGeorefGUI.bat --diagnose-map-picker`; confirm CLR and EdgeChromium checks pass, WebView2 is detected, and the minimal local test window appears. Close it manually.
9. Launch normally twice. Time the second run and confirm it uses the fast path (no ArcPy, ArcGIS API, or GDAL verifier imports in the setup log) and opens materially faster than the former ~22-second path.
10. Confirm a simultaneous repair is refused while the app is running.
11. Review the log in `%LOCALAPPDATA%\SimpleGeorefGUI\logs\` for discovery, copy, package, `pip check`, verification, and launch details without credentials/tokens.

Automated deployment logic is covered by `tests/test_windows_deployment.py`; those tests use temporary paths and mocks and do not alter ArcGIS Pro.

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
5. AOI panel point list is scrollable when many AOI vertices are present.

## Image Load And Navigation

1. Open a sample raster image via `File → Open Image...`.
2. Verify image appears in main canvas.
3. Verify thumbnail appears and viewport rectangle updates while panning/zooming.
4. Verify `Zoom In`, `Zoom Out`, `Zoom 1:1`, and `Full Extent` actions work.

## Standard GCP Workflow

1. Set projection via `Georeference → Set Projection`.
2. Start `Add Ground Control Point`, click the image, and confirm the Map Coordinates dialog includes both `Coordinate from map...` and `Enter Carter Coordinate...`.
3. Open the Carter dialog and enter section `11`, township `2S`, range `47E`, N-S distance `1750` `FSL`, and E-W distance `1900` `FWL`.
4. Choose `Use Coordinate` and verify the Map Coordinates dialog is populated with X/longitude approximately `-85.5935471530`, Y/latitude approximately `36.3714736806`, and input EPSG `4267 - NAD27 (degrees)`.
5. Accept the coordinate, then add enough GCPs to have at least 3 using `Add Ground Control Point`.
6. Open GCP table and verify rows, enable toggles, and residual metrics update.
7. Confirm affine matrix and translation vector appear in Georeferencing panel.

## Synthetic Workflow

1. Measure image scale (`Georeference → Measure Image Scale`).
2. Add single GCP + azimuth (`Georeference → Add Single GCP / Azimuth`).
3. Confirm its Map Coordinates dialog also opens the Carter dialog and a valid Carter coordinate populates NAD27 X/Y with input EPSG `4267`.
4. Complete either azimuth-line action and confirm synthetic method appears and the affine solution updates.

## AOI Workflow

1. Draw AOI with 3+ points.
2. Confirm AOI polygon displays.
3. Toggle AOI visibility and verify canvas state changes.
4. Use the rectangular AOI tool and confirm two clicks create a valid rectangular AOI.
5. Use the orthogonal AOI tool and confirm each new segment snaps perpendicular to the previous segment; hold Ctrl to place a free-angle segment.

## Export Workflow

1. Save georeferencing info JSON (`Georeference → Save Georeferencing Info...`).
2. Load the saved JSON and confirm state restores (`Georeference → Load Georeferencing Info...`).
3. Export world file (`File → Export World File...`) and confirm output file exists.
4. Export vector features (`File → Export Vector Features...`) to GeoJSON when GDAL is available.
5. Save TIFF (`File → Save As TIFF Image...`) and verify output file creation.
6. If a file-name schema is loaded, verify `Attributes → Set Output File Name Templates...` allows inserting schema tags and updates initial file names in georeferencing JSON, world file, and vector export dialogs.

## Optional Feature Checks

Run only when dependencies are installed:

- PDF open (PyMuPDF)
- Embedded map picker (pywebview):
  1. After the minimal `--diagnose-map-picker` window succeeds, open **Coordinate from map...** in the real application.
  2. Confirm the EdgeChromium window opens and `georef_agol_map.html` loads from a local `127.0.0.1` URL.
  3. Confirm the configured web map loads and SSO/token access still works when required.
  4. Click the map and confirm X/Y plus the returned WKID populate the Tkinter Map Coordinates dialog.
  5. Close the Map Picker and confirm its child process/local server terminate without freezing the parent.
  6. Reopen it and confirm saved map/window state is restored.
  7. If startup fails, confirm the parent shows a concise reason and a redacted `%LOCALAPPDATA%\SimpleGeorefGUI\logs\map-picker-*.log` path.
- ArcGIS Online login/export (arcgis)
- ArcGIS Online browser SSO login (configure `oauth_client_id` in `code/georef_portal_settings.json`)
- ArcGIS Online browser SSO callback capture using a loopback `oauth_redirect_uri` (when redirect URI is registered in AGOL)
- ArcGIS Online browser SSO cache restore (`code/georef_arcgis_oauth_session.json` restores sign-in on restart)
- ArcGIS Online direct sign-in token restore on restart (when token is still valid)
- ArcGIS Online export and map picker token pre-refresh from SSO cache when refresh token is still valid
- ArcGIS Online sign-out clears active session and local token cache
- ArcGIS Online web tile publish from a small georeferenced image (run in an ArcGIS Pro Python environment):
  1. Choose `File → Publish Web Tile Layer to ArcGIS Online...`.
  2. Confirm the dialog lists the user's My Content folders, groups, and owned hosted raster tile layers without emitting `InsecureRequestWarning`.
  3. Use a unique service name and a small cache range (for example levels 15–16 for a local test image).
  4. Publish privately and confirm both a Tile Package item and hosted tile layer appear in the selected folder.
  5. Open the hosted layer over a basemap and confirm placement, Web Mercator tiling, image appearance, visible scale range, and transparent reprojection edge wedges.
  6. Confirm sharing completes without an `Item.share` deprecation warning.
  7. Repeat with organization or test-group sharing when authorized and confirm access.
  8. Test source-package deletion only with disposable content. Confirm the app waits for the cache job, removes the package afterward, and the hosted layer still draws after refreshing its item page and a web map.
  9. For a disposable production layer, choose **Replace an existing owned hosted tile layer** in the dialog.
  10. Confirm the target picker, timestamped update/temporary-archive service names, metadata option, automatic-cleanup note, and confirmation prompt are correct.
  11. Start a disposable cache job on the target, if practical, and confirm preflight returns to the dialog without creating a Tile Package or update layer.
  12. Complete the replacement and confirm the app waits for cache processing without publishing duplicate update items.
  13. Confirm the production item ID, URL, and sharing are unchanged.
  14. Confirm the corrected transparent cache is displayed by the production layer and neither the temporary archive layer nor uploaded Tile Package remains in My Content.
- File Geodatabase and ArcPy workflows (arcpy in ArcGIS Pro environment): export a small AOI to a File Geodatabase and open the result in ArcGIS Pro.
- ArcGIS Online AOI export: sign in with the application's SSO flow, export a disposable AOI, and verify the hosted feature content.
- GeoTIFF regression: export a georeferenced TIFF, add it to ArcGIS Pro, and confirm placement.
- Hosted web-tile regression: publish a disposable small image and verify the hosted layer draws before removing the test content.

## Pass Criteria

- No unhandled exceptions in normal workflows.
- Existing core workflows remain functional.
- Output files are created with expected formats and load in downstream tools.
