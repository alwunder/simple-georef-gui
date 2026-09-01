# Map Picker Configuration

The map picker lets you click a web map and send map coordinates back to SimpleGeorefGUI. It is useful when you know the approximate location of the scanned map and want to choose GCP map coordinates from an online reference map.

## How The Map Picker Works

1. SimpleGeorefGUI starts an embedded map picker window.
2. The map picker loads the configured web map or service.
3. You click a location in the map picker.
4. The clicked coordinate is returned to the georeferencing workflow.

Internally, the map picker is served from a local loopback address such as `http://127.0.0.1:<port>/`. This avoids browser restrictions that can occur when opening web map code directly from `file://` URLs.

The ArcGIS Pro deployment pins `pywebview==6.2.1` with `pythonnet==3.1.0` and `clr_loader==0.3.1` for Windows/Python 3.13 compatibility. EdgeChromium also requires the Microsoft WebView2 Runtime.

## Configuration Files

| File | Purpose | Notes |
| --- | --- | --- |
| `%LOCALAPPDATA%\SimpleGeorefGUI\georef_portal_settings.json` | Per-user map picker and ArcGIS portal settings. | Created from the packaged defaults on first use; safe to edit carefully. |
| `%LOCALAPPDATA%\SimpleGeorefGUI\georef_map_picker_state.json` | Per-user cache of previous map picker state. | Usually safe to delete if you want to reset remembered state. |
| `%LOCALAPPDATA%\SimpleGeorefGUI\georef_arcgis_oauth_session.json` | Per-user ArcGIS OAuth/session cache. | Treat as sensitive; do not share or commit active tokens. |

On non-Windows systems, the equivalent directory is `$XDG_DATA_HOME/simple-georef-gui` (normally `~/.local/share/simple-georef-gui`) or `~/Library/Application Support/SimpleGeorefGUI` on macOS. `SIMPLE_GEOREF_GUI_DATA_DIR` can override the location for managed or test environments. Older files beside the source modules are read and migrated automatically when no per-user file exists.

## Common Settings

| Setting | Purpose |
| --- | --- |
| `portal_url` | Portal URL, ArcGIS Online URL, or compatible public endpoint depending on the map source. |
| `webmap_id` | ArcGIS Online web map item ID. Required for AGOL web map workflows. |
| `username` | Optional saved username for direct ArcGIS sign-in. |
| `oauth_client_id` | Required for browser/SSO sign-in to secured ArcGIS content. |
| `oauth_redirect_uri` | Redirect URI used by OAuth browser sign-in. |
| `_alt_id` | Optional fallback ArcGIS web map item ID. |

## Public ArcGIS Online Web Map

Use this when the web map and all required layers are public.

Typical requirements:

- `portal_url`,
- `webmap_id`.

No sign-in or token is required if the web map and layers are public.

Example concept:

```json
{
  "portal_url": "https://www.arcgis.com",
  "webmap_id": "your_public_webmap_item_id"
}
```

## Private Or Organization ArcGIS Online Web Map

Use this when the web map or layers require an ArcGIS Online account.

Typical requirements:

- `portal_url`,
- `webmap_id`,
- an account with permission to view the map and layers,
- `oauth_client_id` if using browser/SSO sign-in.

Example concept:

```json
{
  "portal_url": "https://your-org.maps.arcgis.com",
  "webmap_id": "your_private_webmap_item_id",
  "oauth_client_id": "your_oauth_client_id",
  "oauth_redirect_uri": "http://127.0.0.1:8765/oauth/callback"
}
```

For full sign-in details, see [ArcGIS Online Authentication](arcgis_online_auth.md).

## Public REST Endpoint Or Other Map Services

The map picker can also be configured for public endpoint-style workflows when supported by the map picker page and service. This is useful for public map services that do not require ArcGIS Online sign-in.

When using a public REST endpoint, other ArcGIS Online web map settings may not apply. In particular, a public REST endpoint workflow should not require username, OAuth client ID, client secret, or token settings unless the endpoint itself is secured.

Example concept:

```json
{
  "portal_url": "https://example.gov/arcgis/rest/services/PublicMap/MapServer"
}
```

The exact service URL and behavior depend on the map service you want to use and how the local map picker page is configured to consume that service.

## Remembered Map State

The map picker stores local state so it can remember previous settings such as window size, map extent, selected base map, and layer visibility. If the picker opens to an unexpected state, close the app and remove `%LOCALAPPDATA%\SimpleGeorefGUI\georef_map_picker_state.json` to reset remembered state.

## Troubleshooting

Before testing ArcGIS Online configuration, run:

```bat
"Run SimpleGeorefGUI.bat" --diagnose-map-picker
```

The command reports the managed Python executable/version, pywebview/pythonnet/clr_loader versions, CLR and EdgeChromium backend import results, and WebView2 Runtime registry detection. It then opens a minimal local test window that does not use ArcGIS Online, tokens, or the configured web map. Close it manually after confirming the test message appears.

If the real Map Picker child process fails, the Tkinter parent remains open and reports a `map-picker-*.log` path under `%LOCALAPPDATA%\SimpleGeorefGUI\logs\`. The log contains package/runtime details and the child traceback; credential and token forms are redacted.

| Problem | Things to check |
| --- | --- |
| Map picker window does not open | Run `--diagnose-map-picker`; confirm pywebview 6.2.1, pythonnet 3.1.0, CLR, EdgeChromium, and WebView2 are reported available. |
| Public web map does not load | Confirm the web map ID is correct and that all layers are public. |
| Private web map does not load | Sign in to ArcGIS Online and confirm account permissions. |
| SSO sign-in fails | Confirm OAuth client ID and redirect URI settings. |
| Picker opens to old location | Delete `%LOCALAPPDATA%\SimpleGeorefGUI\georef_map_picker_state.json` to reset cached map state. |
