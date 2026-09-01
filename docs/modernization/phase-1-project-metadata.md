# Modernization Phase 1: Project Metadata

## Scope And Baseline

Phase 1 makes project metadata authoritative without restructuring or changing
the application. Work began from clean `main` at
`a7118732a44e8c2124ae9040d3f57c351974d0db` on branch
`modernization/phase-1-metadata`.

The before/after assessment used Python Deployment Builder (PDB) `main` at
`1e6ce95f540ce71dd64c7549ebfd7f4f9d64493b`. PDB was installed from that local
checkout into a temporary environment outside this repository. Assessment and
planning were static; they did not import or execute SimpleGeorefGUI code.

## Analyze: Before

Before Phase 1, project identity, Python support, and dependencies came from the
repository name, documentation, imports, and requirements files. There was no
standardized project metadata, no authoritative application version, and no
declared entry point. PDB found the high-confidence candidate
`simple_georef_gui.py -> code.georef_main:main`, but correctly did not promote a
heuristic candidate into a launch contract.

The baseline commands reported:

- `pdbuilder assess <SGG>`: YELLOW; nine structural guidance items.
- `pdbuilder plan <SGG>`: `BLOCKED_PENDING_ENTRYPOINT`.
- `pdbuilder plan <SGG> --online`: `BLOCKED_PENDING_ENTRYPOINT`.
- blockers: `ENTRYPOINT_DECLARATION_REQUIRED` and
  `LOCKFILE_GENERATION_REQUIRED`.
- requirements groups `all`, `arcgis-pro`, `core`, and `optional` were detected
  as legacy/implicit rather than authoritative selectable extras.

PDB also identified repository-adjacent runtime resources, source-adjacent
mutable state, the existing ArcGIS Pro vendor-runtime deployment, the external
WebView2 runtime, and the source-only `proxy_tools==0.1.0` evidence in the
ArcGIS Pro deployment constraints.

## Understand: Metadata Decisions

The canonical distribution name is `simple-georef-gui`, supported by the
repository name and the human product name `SimpleGeorefGUI`.

No release tags or current version constant existed. SimpleGeorefGUI
historically used the launcher filename `simple_georef_v1_03.py`; formal
application version metadata was later removed when that file became
`simple_georef_gui.py`. Phase 1 explicitly adopts the PEP 440-normalized value
`1.3` as the authoritative baseline for the current project. This is a metadata
baseline decision, not evidence that every later feature was released as 1.3,
and it does not reuse `deployment/setup_environment.py`'s unrelated deployment
implementation version.

Documentation and the ArcGIS deployment compatibility check both establish
Python 3.10 as the existing lower bound. The metadata therefore declares
`requires-python = ">=3.10"` for the portable application. It does not assert
that PDB controls the Python version supplied by ArcGIS Pro.

The established core install contract remains Pillow, NumPy, pyproj, and
PyMuPDF 1.24.3 or newer. Existing evidence does not justify inventing lower or
upper bounds for Pillow, NumPy, or pyproj, so those constraints remain unchanged.

The optional groups represented honestly now are:

- `map`: the directly imported `pywebview>=6,<7` capability;
- `arcgis-online`: the pip-installable ArcGIS API for Python;
- `gdal`: the platform-sensitive GDAL Python bindings;
- `dev`: existing pytest tooling and a Python 3.10 TOML parser fallback.

ArcPy is not a pip dependency. The exact `pythonnet`, `clr_loader`, and
source-only `proxy_tools` pins remain specific to the validated ArcGIS Pro
deployment constraints rather than being presented as a universal map extra.
The full ArcGIS capability matrix is deferred because ArcPy, ArcGIS API for
Python, and GDAL have distinct runtime and installation contracts.

## Improve: One Structural Change

`pyproject.toml` now authoritatively declares:

- setuptools as the build backend;
- distribution identity and static version;
- supported Python;
- portable core dependencies and optional groups;
- `simple-georef-gui = simple_georef_gui_app.georef_main:main` under
  `[project.gui-scripts]`;
- an explicit transitional setuptools mapping from the physical `code/`
  directory to the installed `simple_georef_gui_app` package;
- immutable package data under `simple_georef_gui_app/assets/`, plus
  `georef_agol_map.html` and `georef_portal_settings.json` in that installed
  package.

The source directory remains physically named `code/`, and source-tree launchers
continue to import `code.georef_main`. The wheel does not expose that name:
setuptools installs the same files as `simple_georef_gui_app`, avoiding the
standard-library `code.py` collision. This dual namespace is transitional; a
later physical package rename and possible `src/` layout may simplify the
project. Explicit package selection prevents setuptools from including tests,
deployment helpers, docs, snippets, or development tooling.

Mutable files such as `georef_arcgis_oauth_session.json` and
`georef_map_picker_state.json` are deliberately excluded from package data and
are stored in the platform's writable per-user application-data directory.
Existing source-adjacent files are migrated on first use, while the packaged
portal settings remain an immutable template copied to the user directory.
Immutable icon and toolbar paths now resolve from the importing module's directory, so
the same lookup works from `code/` in a checkout and
`simple_georef_gui_app/` in site-packages. The HTML map and portal-settings
template use installed-safe module-relative package paths; mutable settings are
read from the per-user copy described below.

The requirements files remain temporarily for compatibility and established
Windows workflows. `pyproject.toml` is authoritative for portable metadata;
the ArcGIS Pro manifest and constraints remain authoritative for the existing
vendor-environment clone. A static test keeps the duplicated core dependency
names aligned. The usable optional and combined compatibility manifests now
match the authoritative portable `pywebview>=6,<7` range. No ArcGIS launcher,
environment setup behavior, ArcGIS requirements fingerprint, or constraint was
changed.

## Focused Review And Phase 1B

Initial Phase 1 metadata made PDB's entry-point blocker disappear, but that was
only a syntactic result. A clean wheel install from outside the repository then
showed two high-severity contract defects: Python resolved `code` to its
standard-library `code.py`, so `code.georef_main` could not import, and essential
startup icons still depended on the repository/current working directory.

Phase 1B corrects the contract without a broad source-layout refactor. The
checkout remains `code/`, the installed namespace is
`simple_georef_gui_app`, intra-package imports remain relative, and immutable
resources are module-relative. Wheel content and `EntryPoint.load()` are tested
from an arbitrary external working directory. This is the teaching distinction:

```text
syntactically valid metadata != proven installable application contract
```

PDB backlog observation: a top-level application package that shares a Python
standard-library module name can produce valid-looking but unusable installed
entry-point metadata. Future guidance could report
`STANDARD_LIBRARY_PACKAGE_NAME_COLLISION`; Phase 1B does not modify PDB.

## PR Review: Per-User Mutable State

PR review identified that installed execution still treated the package
directory as writable for portal settings, Map Picker state, and the ArcGIS
OAuth session cache. Commit
`843d9e81fd29e5445167739ae853b6ba6f139c4f` completes the Phase 1 application
contract by separating immutable package resources from mutable current-user
data.

Packaged portal settings remain an immutable default template. On first use,
the application copies packaged or legacy settings into the per-user data
directory. Map Picker state and OAuth session data are also stored there, with
controlled first-use migration from legacy source-adjacent files. OAuth
migration removes the legacy cache only after the destination save succeeds;
a failed save retains the only existing cache. `SIMPLE_GEOREF_GUI_DATA_DIR`
provides an explicit override for managed and test environments without
changing normal platform defaults.

The final Phase 1 architecture is therefore:

- immutable code, icons, HTML, and default settings in the source/installed
  package;
- mutable portal settings, Map Picker state, and OAuth session data in the
  platform's per-user application-data directory.

## Analyze Again: After

The after commands reported:

- `pdbuilder assess <SGG>`: YELLOW; authoritative metadata and entry-point good
  practices detected.
- `pdbuilder plan <SGG>`: `BLOCKED_PENDING_LOCKFILE`.
- `pdbuilder plan <SGG> --online`: `BLOCKED_PENDING_LOCKFILE`.
- authoritative installed target:
  `simple_georef_gui_app.georef_main:main`.
- sole blocker: `LOCKFILE_GENERATION_REQUIRED`.

`STANDARDIZED_METADATA_RECOMMENDED` became
`STANDARDIZED_METADATA_PRESENT`, and `ENTRYPOINT_DECLARATION_REQUIRED` became
`AUTHORITATIVE_ENTRYPOINT_DECLARED`. Project identity, version,
`requires-python`, core dependency authority, and selectable optional groups are
now resolved statically. PDB reports
`ENTRYPOINT_CANDIDATE_DISAGREES_WITH_METADATA` because the legacy source-tree
candidate intentionally uses `code.georef_main`; the independently tested
installed target remains authoritative and the difference is documented rather
than hidden.

Intentionally remaining guidance includes the lockfile blocker, legacy
requirements-group descriptions, existing deployment architecture, the
unsupported ArcGIS Pro vendor-runtime backend, and WebView2 external-runtime
evidence. PDB's online plan now evaluates the selected portable core by
default; deployment-support evidence still records `proxy_tools==0.1.0`, while
the source-only artifact is relevant when planning the ArcGIS-specific map
backend rather than the unselected portable extras.
PDB also continues to describe the source-tree HTML as repository-adjacent;
the wheel inspection and external install test supply the package-data proof
that this static source-layout warning cannot establish by itself.

After state relocation, PDB recognizes Map Picker state and portal settings as
`user_local` writes and detects the `SIMPLE_GEOREF_GUI_DATA_DIR`, `LOCALAPPDATA`,
`APPDATA`, and `XDG_DATA_HOME` configuration evidence. It still infers the OAuth
cache write as `project_local` through helper-method indirection and therefore
retains `SOURCE_ADJACENT_MUTABLE_STATE`. Controlled source and installed tests
prove that OAuth state is per-user, so this remaining warning is recorded as a
PDB static-analysis backlog observation rather than deferred application work.

The overall result remains YELLOW by design. Phase 1 exposes the next natural
readiness boundary without creating a lockfile solely to change PDB's rating:

```text
analyze -> understand -> make one structural improvement -> analyze again
```

## Verification

- Baseline automated suite: 91 passed on Python 3.13.7.
- Initial Phase 1 suite: 95 passed on Python 3.13.7.
- Phase 1B suite before the PR follow-up: 102 passed on Python 3.13.7.
- Final Phase 1 suite: 108 passed on Python 3.13.7, including static metadata,
  disposable wheel-content, installed entry-point, arbitrary-working-directory
  resources, per-user storage, and controlled legacy migration tests. No test
  opens the Tk GUI.
- Independent final artifact: `simple_georef_gui-1.3-py3-none-any.whl`, 280,637
  bytes, SHA-256
  `36727b39686393128de7e0cd518e82180a19f5569f5a5616a91bb1a58053be75`.
  It contains only `simple_georef_gui_app` and distribution metadata at the
  top level; 13 Python modules, 75 asset files, the map HTML, and portal
  settings are present. Tests, docs, deployment helpers, snippets, caches,
  IDE files, and mutable state are absent.
- A normal clean-venv install with core dependencies loaded the GUI entry point
  from an unrelated working directory. Python still resolved `code` to its
  standard-library `code.py`, which no longer conflicts with the application.
- With `SIMPLE_GEOREF_GUI_DATA_DIR` targeting an external temporary directory,
  the installed application created portal settings, Map Picker state, and a
  test-only OAuth cache beneath that directory without writing mutable files
  under site-packages. `pip check` reported no broken requirements.
- Ruff: no configuration or executable was present in the project environment,
  so no Ruff baseline was available and no lint tool was added by convention.
- The legacy Python launcher still delegates to `code.georef_main:main`.
- The BAT launchers, deployment Python files, ArcGIS requirements/constraints,
  and application workflows are unchanged. Runtime source edits are limited to
  module-relative immutable resource resolution and per-user mutable-state
  storage/migration.
- No ArcGIS environment was copied, repaired, installed into, deleted, or
  launched during verification.
