# ArcGIS Online Web Tile Publishing

SimpleGeorefGUI can publish the current georeferenced image as an ArcGIS Online hosted raster tile layer. This is separate from AOI feature publishing: the image itself becomes a cached web layer suitable for web maps and applications.

## Requirements

All of the following are required:

- an open image with a valid affine georeferencing solution,
- an EPSG code assigned to the image coordinates,
- the ArcGIS API for Python (`arcgis`),
- GDAL (`osgeo`) for converting the projected alpha edge to a raster NoData mask,
- ArcPy in a licensed ArcGIS Pro Python environment,
- an ArcGIS Online organizational account,
- permission to create content and publish hosted tile layers,
- enough local temporary disk space for the projected raster, cache, and `.tpkx` package,
- enough ArcGIS Online storage and credits for the uploaded package and hosted tiles.

ArcPy is not installed from this repository's pip requirement files. Run the application from the Python environment supplied by ArcGIS Pro and install the optional requirements in that environment if `arcgis` or `osgeo` is unavailable.

## Workflow

1. Complete georeferencing and set the source EPSG code.
2. Choose **File → Publish Web Tile Layer to ArcGIS Online...**.
3. Sign in if the application does not already have a usable ArcGIS Online session.
4. Choose whether to publish a new layer or replace an existing owned layer.
5. Set the item metadata, destination folder, cache levels, and applicable sharing or replacement options.
6. Click **Publish** or **Publish and Replace**.

The application then:

1. writes a temporary lossless RGBA GeoTIFF with the current affine transform and source CRS,
2. uses ArcPy to reproject the raster to EPSG:3857,
3. converts the projected alpha band to an internal GeoTIFF validity mask so reprojection wedges are NoData,
4. builds a local tile cache using ArcPy's `ARCGISONLINE_SCHEME`,
5. exports the cache as a Compact V2 `.tpkx`,
6. uploads the tile package to the selected folder in the user's **My Content**,
7. publishes the package as a hosted tile layer,
8. waits for ArcGIS Online's tile-cache job to finish,
9. applies sharing to a new layer or replaces the selected production layer,
10. applies the selected package-retention choice for a new publication, or moves the temporary archive and source package to the recycle bin after a successful replacement.

Local temporary files are removed when the operation completes or fails.

## Publishing Options

| Option | Purpose |
| --- | --- |
| Layer title | Human-readable ArcGIS Online item title. |
| Publishing mode | Creates a new layer or publishes an update and replaces an existing owned hosted raster tile layer. |
| Target layer | Existing owned hosted raster tile layer to update. Owned hosted `Map Service` candidates are listed and the selected target is validated before caching. |
| Archive service | Unique temporary service name used for the production layer's previous cache during replacement. |
| Replace item information | Optionally replaces the target's title, summary, description, tags, and thumbnail with the update item's information. |
| Service name | Unique hosted service name. In replacement mode this is the temporary update service. The application generates a timestamped name and checks availability before cache generation. |
| Summary | Short item-page summary. |
| Description | Longer provenance, purpose, or use-constraint text. |
| Tags | Comma-separated search tags; at least one is required. |
| My Content folder | Root or subfolder owned by the signed-in user. ArcGIS Online groups are sharing destinations, not content folders. |
| Minimum/maximum cache levels | ArcGIS Online levels of detail from 0 through 23. |
| Resampling | `BILINEAR` by default; `NEAREST` is useful for categorical or hard-edged imagery, while `CUBIC` can produce smoother continuous imagery. |
| Organization/public sharing | Sets a new hosted tile layer's general access. Replacement preserves the target's existing sharing. |
| Groups | Shares a new hosted tile layer with selected groups available to the account. |
| Delete uploaded tile package | For new publications, optionally removes the source package after the hosted layer publishes and its cache job finishes. Replacement mode disables this choice because it moves the package and temporary archive to the recycle bin after success. |

## Cache Levels, Time, And Storage

The selected levels use the fixed ArcGIS Online / Bing Maps / Google Maps tiling scheme. A higher maximum level means a finer display scale and potentially many more tiles.

- Start with the lowest maximum level that meets the intended viewing scale.
- Very detailed levels can make local cache generation, upload, and hosted storage substantially larger.
- The package contains tiles for the image extent, but ArcPy can create supertiles beyond the exact edge while building the cache.
- ArcGIS Online hosting, storage, and tile-related operations can consume credits.

The default range is levels 0 through 19. Adjust it when the source image resolution or intended web-map scale does not justify that range.

## Replacing An Existing Tile Layer

Replacement mode is designed for updating a production layer without changing references in web maps or applications.

1. The app lists hosted raster tile layers owned by the signed-in account.
2. After a target is selected, it generates unique timestamped update and temporary archive service names. Both can be edited.
3. Before building the cache, the app confirms that the target is a cached Web Mercator raster tile layer using the 256-pixel ArcGIS Online / Bing Maps / Google Maps origin and level-of-detail scales and checks that the target has no active cache jobs.
4. The corrected image is packaged and published as a private update tile layer.
5. The app waits for the update layer's ArcGIS Online cache job to finish.
6. ArcGIS Online replaces the target's cache and temporarily moves the previous production cache under the archive name. If ArcGIS Online briefly retains a completed job lock, the app waits and retries with the same update item rather than publishing another one.
7. After ArcGIS confirms the replacement, the app moves the temporary archive layer and uploaded tile package to the recycle bin.

The production target keeps its item ID, service URL, and sharing. By default, its item-page information also remains unchanged. Enable **Replace item information** to import the update's title, summary, description, tags, and thumbnail.

For raster tile layers, ArcGIS Online normally uses the update layer's item ID for the temporary archive. A busy production target is detected before the local cache build and item upload; the app offers to return to the publishing dialog so the user can wait, choose another target, or switch to a unique new publication. If update publication succeeds but replacement still fails for a non-transient reason, the update layer and uploaded package are retained because they may be needed for recovery, and the error identifies the update item. Once replacement succeeds, both temporary items are moved out of My Content and into the recycle bin, where supported by the organization's ArcGIS Online settings. If cleanup cannot delete either item, the success warning identifies the leftover item rather than reporting the replacement itself as failed.

The target and update must have the same owner and compatible tiling schemes. The archive and update service names must both be available before the cache build begins.

## Sharing And Source Retention

The hosted tile layer and its uploaded tile package are separate ArcGIS Online items.

- The application applies sharing choices to newly published tile layers.
- Replacement preserves the production target's existing sharing; its private staging/archive layer and source package are moved to the recycle bin after success.
- For a new publication, the source tile package remains private and retained by default.
- Select the deletion option for a new publication only when the package is not needed for retention or later republishing.

This workflow does not create a service definition (`.sd`) item. ArcGIS Pro creates one in the alternate workflow where ArcGIS Online builds the tile cache; the local-cache workflow used here publishes from a `.tpkx` instead. Creating an additional SD would require authoring and staging an ArcGIS Pro map and would not be the source of the layer published by this workflow.

A service definition is not required to update the hosted layer. The application uses ArcGIS Online's service replacement operation after publishing the compatible TPKX update.

If a publish fails after upload, the application does not delete the uploaded package automatically. The error includes its item ID when available so the user can inspect, retry from, or remove it in ArcGIS Online.

## Troubleshooting

| Problem | Check |
| --- | --- |
| ArcPy is unavailable | Launch with the ArcGIS Pro Python environment. Open ArcGIS Pro and confirm its license and sign-in if ArcPy cannot initialize. |
| GDAL is unavailable | Install the optional requirements into the ArcGIS Pro Python environment and confirm `from osgeo import gdal` succeeds. |
| Sign-in fails | Check portal URL, OAuth client configuration, account credentials, and the authentication guidance in `docs/arcgis_online_auth.md`. |
| `InsecureRequestWarning` appears when the dialog opens | Use the current version, which retrieves owned tile layers in sequential verified pages. If it persists, check the trusted CA configuration for an organizational HTTPS-inspection proxy; do not disable TLS verification or merely suppress the warning. |
| No publishing permission | Use the default Publisher role or a custom role with create-content and hosted-tile publishing privileges. |
| Service name already exists | Change the service name; item titles do not have to be unique, but hosted service names do. |
| No replacement targets are listed | Confirm the signed-in account owns at least one hosted raster tile layer. Group-owned or merely shared layers cannot be replaced by this workflow. |
| Target is associated with a feature layer | Replace is not supported for a tile layer whose cache is driven by an associated hosted feature layer. Choose a standalone tile-package or ArcGIS Pro-published raster tile layer. |
| Target tiling scheme is incompatible | Choose a cached Web Mercator tile layer that uses the ArcGIS Online / Bing Maps / Google Maps scheme. |
| Target reports active cache jobs | Wait for the cache operation to finish or return to the dialog and choose a new publication. The preflight check occurs before any package or hosted layer is created. |
| Replacement fails after update publication | The app waits for cache completion and automatically retries short-lived active-job locks using the same update item. For other failures, note the update layer item ID in the error; the update and package are retained for inspection or a manual **Replace layer** retry. |
| Replacement succeeds but cleanup warns | The production layer is already updated. Use the reported item IDs to inspect or remove the temporary archive or tile package that ArcGIS Online would not delete. |
| New layer exists but does not draw after deleting its package | Rebuild with the current version, which waits for ArcGIS Online cache extraction to finish before deleting the source package. |
| Cache generation is too slow or large | Lower the maximum level of detail and confirm the georeferenced image extent is reasonable. |
| Reprojection fails | Confirm the source EPSG code matches the coordinates and that the ArcGIS coordinate-system data needed by the transformation is installed. |
| Projected edge wedges appear opaque | Rebuild with the current version, choose replacement mode, and replace the affected production layer. |
| Upload or publish fails | Check connectivity, package size, account storage/credits, organization publishing rules, and the uploaded package item noted in the error. |
| Some groups were not shared | Confirm that the account can share to each group and that the group's contribution settings allow the item. |

## Esri References

- [Publish hosted tile layers from files](https://doc.arcgis.com/en/arcgis-online/manage-data/publish-tiles.htm)
- [Manage hosted tile layers](https://doc.arcgis.com/en/arcgis-online/manage-data/manage-hosted-tile-layers.htm)
- [Replace Service](https://developers.arcgis.com/rest/users-groups-and-items/replace-service/)
- [Replace Web Layer](https://pro.arcgis.com/en/pro-app/latest/tool-reference/server/replace-web-layer.htm)
- [Manage Tile Cache](https://pro.arcgis.com/en/pro-app/latest/tool-reference/data-management/manage-tile-cache.htm)
- [Export Tile Cache](https://pro.arcgis.com/en/pro-app/latest/tool-reference/data-management/export-tile-cache.htm)
- [Project Raster](https://pro.arcgis.com/en/pro-app/latest/tool-reference/data-management/project-raster.htm)
- [Publishing packages as web layers with the ArcGIS API for Python](https://developers.arcgis.com/python/latest/samples/publishing-packages-as-web-layers/)
