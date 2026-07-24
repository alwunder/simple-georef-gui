# TIFF Export Notes

TIFF export may require external TIFF tooling beyond Python packages. If the app launches normally but TIFF export fails at export time, the issue may be related to system-level TIFF support rather than the core georeferencing workflow.

## Why TIFF Export Can Be Environment-Dependent

TIFF and GeoTIFF support can depend on:

- Python image libraries,
- system-level LibTIFF binaries or shared libraries,
- TIFF command-line utilities,
- whether those binaries are discoverable on `PATH`,
- how your Python environment loads shared libraries.

Installing Python requirements may not be sufficient by itself in every environment.

## Common Symptom

The app launches and core georeferencing tools work, but TIFF export fails only when you try to save or export a TIFF.

## Things To Check

1. Verify that LibTIFF or equivalent TIFF tooling is installed for your platform.
2. Verify that TIFF tools can run from a terminal in the same environment used to launch the app.
3. Verify that the TIFF binary directory is on `PATH`.
4. Restart your terminal, IDE, or shell after changing `PATH`.
5. If prebuilt binaries are unavailable for your environment, install or build LibTIFF using platform-appropriate instructions.

## Recommended Troubleshooting Order

If you do not need TIFF export immediately, validate the core workflow first:

1. Launch the app.
2. Open an image.
3. Set a projection.
4. Add GCPs or use the synthetic workflow.
5. Export a world file or georeferencing JSON.
6. Return to TIFF tooling only after core georeferencing is confirmed.

This helps separate app setup problems from TIFF-specific environment problems.
