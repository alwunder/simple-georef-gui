# ArcGIS Online Authentication

SimpleGeorefGUI can use ArcGIS Online credentials for private map picker web maps, hosted feature layer export, and hosted web tile publishing. You do not need to sign in for public web maps or public services that do not require a token.

All ArcGIS GIS sessions explicitly verify HTTPS certificates. The application does not suppress `InsecureRequestWarning` or intentionally fall back to unverified requests.

## When Sign-In Is Required

Sign in to ArcGIS Online when:

- the map picker uses a private or organization-only ArcGIS Online web map,
- the map picker uses secured layers that require a token,
- you export AOI features to an ArcGIS Online hosted feature layer,
- you publish a georeferenced image as an ArcGIS Online hosted web tile layer.

When ArcGIS Online hosted feature layer export is used, the app may search editable feature content available to the signed-in account, including content shared through groups, not only layers owned by that user.

## Supported Sign-In Methods

The ArcGIS Online sign-in dialog supports two paths:

- **Sign In** for individual username/password accounts.
- **Single Sign-On (via Browser)** for organizational accounts that use SSO, MFA, conditional access, or other identity-provider controls.

## Username/Password Method

Use this method for single-user ArcGIS Online accounts that support direct username/password authentication.

How it works:

1. The app asks for `portal_url`, username, and password.
2. The app creates an ArcGIS GIS session using those credentials.
3. The returned token can be reused while it remains valid.
4. Session information may be cached locally for restart restoration while valid.

This method may not work for organizations that require browser-based SSO.

## Browser/SSO OAuth Method

Use this method for organizations that authenticate through a browser, SSO, MFA, or other identity-provider controls.

Requirements:

- `portal_url`,
- a valid ArcGIS OAuth 2.0 app client ID in `oauth_client_id`,
- an OAuth redirect URI that is registered in the ArcGIS OAuth app settings when automatic callback capture is used.

How it works:

1. The app opens a browser sign-in URL.
2. You sign in through your organization's normal identity provider.
3. If the redirect URI is configured as a loopback callback, the app captures the authorization response automatically.
4. The app exchanges the authorization code for an authentication token using PKCE.
5. Your password is not typed directly into SimpleGeorefGUI during browser/SSO login.

If the browser does not launch automatically, the sign-in dialog includes a way to copy the sign-in URL and open it manually.

## Portal Settings

Packaged ArcGIS and map picker defaults are copied on first use to the current
user's `%LOCALAPPDATA%\SimpleGeorefGUI\georef_portal_settings.json`. Edit that
per-user copy rather than files in the application installation directory.

Common settings include:

| Setting | Purpose |
| --- | --- |
| `portal_url` | ArcGIS Online, an organizational portal URL, or a compatible public endpoint depending on workflow. |
| `username` | Optional saved username for repeated direct sign-in. Not required for public maps or browser SSO. |
| `webmap_id` | ArcGIS Online web map item ID for AGOL-backed map picker workflows. |
| `oauth_client_id` | Required for browser/SSO OAuth sign-in. |
| `oauth_client_secret` | Usually not required for desktop/native-style PKCE sign-in; may be needed by some portal configurations. |
| `oauth_redirect_uri` | Redirect URI registered in the ArcGIS OAuth app settings. For automatic callback capture, use a registered loopback URI such as `http://127.0.0.1:8765/oauth/callback`. |
| `oauth_expiration_minutes` | Requested session duration. The project default is commonly two weeks (`20160` minutes). |
| `_alt_id` | Optional fallback web map ID. |

## Token Handling And Local Cache

After a successful sign-in, the app can use the authenticated session for:

- secured map picker web maps,
- ArcGIS Online hosted feature layer export,
- ArcGIS Online hosted web tile publishing.

Local OAuth/session cache data may be stored in:

```text
%LOCALAPPDATA%\SimpleGeorefGUI\georef_arcgis_oauth_session.json
```

Treat this file as sensitive:

- do not share it,
- do not email it,
- do not publish it,
- do not commit an active token cache to a public repository.

Access tokens are usually short-lived. Browser/SSO workflows may use refresh-token exchange when available to keep sessions active until refresh-token expiration. On later launches, the app attempts to restore sign-in from the local cache when possible.

Use **File → ArcGIS Online Sign Out** to clear the current ArcGIS session and local token cache when switching accounts or cleaning up for security.

## Troubleshooting

| Problem | Things to check |
| --- | --- |
| SSO button fails | Confirm `oauth_client_id` is populated and valid. |
| Browser sign-in succeeds but app does not receive token | Confirm `oauth_redirect_uri` is registered exactly in the OAuth app settings. |
| Private map does not load | Confirm the signed-in account can access the web map and all layers. |
| Hosted feature export cannot find a target layer | Confirm the account can edit the target feature layer and that the layer is shared appropriately. |
| Hosted tile publishing is denied | Confirm the account can create content and publish hosted tile layers; see `docs/arcgis_online_tile_publish.md`. |
| `InsecureRequestWarning` appears while opening tile publishing | Use the current application version, which pages owned-layer discovery without the ArcGIS API bulk-search worker path. If the warning persists, check whether a corporate HTTPS-inspection proxy or private certificate authority must be added to the Python environment's trusted CA store. Do not suppress the warning or disable certificate verification. |
| Need to switch users | Use **File → ArcGIS Online Sign Out** and sign in again. |
