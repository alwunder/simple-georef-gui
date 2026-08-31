# AGENTS.md

## Repository Purpose

This repository contains a Python Tkinter desktop utility for georeferencing scanned imagery and exporting related geospatial outputs. It is prepared for public GitHub release, so changes should prioritize stability, clear documentation, and Windows-friendly workflows.

## Important Files And Directories

- `simple_georef_gui.py`: application entry point
- `Run SimpleGeorefGUI.bat`: normal Windows ArcGIS Pro-backed launcher
- `Repair SimpleGeorefGUI Environment.bat`: per-user deployment repair entry point
- `deployment/`: Windows discovery, copy, verification, metadata, logging, and launch helpers
- `code/georef_main.py`: main Tk app and shared runtime state
- `code/georef_actions.py`: primary UI callbacks and workflow logic
- `code/georef_canvas.py`: zoom/pan canvas
- `code/georef_crs_trans.py`: CRS and affine helpers
- `code/georef_export.py`: vector export helpers
- `code/georef_gcptable.py`: GCP table UI
- `code/georef_menus.py`: menus and toolbar
- `code/georef_map_picker.py`: embedded map picker host logic
- `code/assets/`: runtime icons/assets
- `code/georef_resources.py`: module-relative immutable resource lookup
- `pyproject.toml`: authoritative project identity, version, Python support, entry point, and portable dependency metadata
- `requirements-core.txt`, `requirements-optional.txt`, `requirements-all.txt`: legacy install compatibility manifests
- `docs/`: release and technical documentation
- `snippets/`: legacy/experimental material (not core runtime)

## How To Run The Application

From repository root:

```bash
python simple_georef_gui.py
```

For the managed Windows / ArcGIS Pro deployment path:

```bat
"Run SimpleGeorefGUI.bat" --dry-run
"Run SimpleGeorefGUI.bat" --diagnose
```

Recommended environment setup:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-core.txt
```

## How To Test Or Manually Verify Changes

- Run automated tests if present.
- Deployment-only tests are in `tests/test_windows_deployment.py` and must not copy, install into, delete, or launch the real ArcGIS Pro environment.
- If no automated tests are present, run the manual smoke test checklist in `docs/manual_smoke_test.md`.
- At minimum verify:
  - app launches
  - image open works
  - georeferencing workflow (standard GCP or synthetic) still works
  - world file export still works
  - vector export dialog opens and basic export path succeeds where dependencies are available

## Coding Conventions

- Read this file before making changes.
- Keep changes small, surgical, and reviewable.
- Preserve existing coding style and naming conventions.
- Use descriptive variable names.
- Use Tkinter APIs compatible with modern Tk/Tkinter releases (Tk 8.6.17+ / 9.0.x).
- Add docstrings for public functions/classes and complex helpers when they improve clarity.
- Add comments only for non-obvious logic, side effects, or constraints.
- Do not rewrite modules from scratch unless explicitly requested.

## Documentation Requirements

When behavior, setup, dependencies, or workflows change, update relevant documentation in the same change set:

- `README.md`
- this `AGENTS.md` file when a durable rule is discovered
- `CODEX_START_PROMPT.md` when collaboration guidance changes
- related docs in `docs/` (including dependency and verification notes)
- inline docstrings/comments for impacted code paths
- sample workflows and troubleshooting notes when applicable

## Dependency Rules

- Treat `pyproject.toml` as authoritative for portable core and optional dependency metadata. Keep legacy `requirements-*.txt` compatibility files aligned without changing the ArcGIS Pro deployment contract.
- Preserve the transitional package mapping: source-tree launchers import `code`, while setuptools installs that directory as `simple_georef_gui_app` to avoid the standard-library `code` module.
- Prefer standard library and existing dependencies.
- Do not add new dependencies unless clearly necessary.
- If adding/changing dependencies:
  - justify in PR/change summary
  - update `requirements-*.txt` files as needed
  - update dependency documentation in `docs/dependency_summary.md` and `README.md`
- Keep optional dependencies optional unless a requirement is explicitly promoted to core.
- For ArcGIS Pro deployment, treat the installed `arcgispro-py3` environment as a read-only template. Never pip-install into it; install only missing `requirements-arcgis-pro.txt` packages into the validated per-user LocalAppData copy.

## GUI Change Rules

- Preserve existing user workflows and interaction patterns unless a behavior change is explicitly requested.
- Be careful with callbacks, event bindings, and tool modes.
- Keep user-facing messages clear and actionable.
- Preserve Windows compatibility and existing file dialogs/output conventions.

## Behavior Preservation Rules

- Do not change user-facing behavior unless required for a bug fix or requested feature.
- If behavior must change, document:
  - what changed
  - why it changed
  - how it was validated
- Do not remove functions unless they are confirmed unused/obsolete and not likely external extension points.
- If a function appears unused but could be an extension point, keep it and add a short note/comment instead of deleting.

## Definition Of Done

A change is complete only when all are true:

1. Requested code changes are implemented.
2. Existing behavior is preserved unless intentional and documented.
3. Relevant docs are updated (`README.md`, inline docs/comments, and `docs/` content as needed).
4. Dependencies are accurately documented and requirement files remain consistent.
5. Tests are run when present, otherwise manual verification steps/results are documented.
6. Final summary includes files changed, behavior impact, and verification performed.
