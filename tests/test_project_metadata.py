"""Static checks for the authoritative project metadata."""

import ast
import os
import subprocess
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PYPROJECT_PATH = PROJECT_ROOT / "pyproject.toml"
GIT_ATTRIBUTES_PATH = PROJECT_ROOT / ".gitattributes"
UV_LOCK_PATH = PROJECT_ROOT / "uv.lock"


def _project_metadata():
    with PYPROJECT_PATH.open("rb") as metadata_file:
        return tomllib.load(metadata_file)


def _requirement_names(requirements_path):
    return {
        line.split("[", 1)[0].split("<", 1)[0].split(">", 1)[0].split("=", 1)[0].strip().lower()
        for line in requirements_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }


def _requirement_lines(requirements_path):
    return {
        line.strip()
        for line in requirements_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }


def test_uv_lock_checkout_policy_preserves_canonical_lf_bytes():
    """Keep the deployment lock byte-stable across Git autocrlf settings."""

    attribute_rules = {
        tuple(line.split())
        for line in GIT_ATTRIBUTES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert ("uv.lock", "text", "eol=lf") in attribute_rules
    assert b"\r\n" not in UV_LOCK_PATH.read_bytes()


def test_existing_autocrlf_checkout_can_refresh_uv_lock_safely(tmp_path):
    """Prove the documented one-file refresh for pre-attribute checkouts."""

    repository = tmp_path / "repository"
    repository.mkdir()
    global_config = tmp_path / "global.gitconfig"
    global_config.write_text("", encoding="utf-8")
    git_environment = os.environ.copy()
    git_environment["GIT_CONFIG_NOSYSTEM"] = "1"
    git_environment["GIT_CONFIG_GLOBAL"] = str(global_config)

    def git(*arguments):
        return subprocess.run(
            ["git", *arguments],
            cwd=repository,
            env=git_environment,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    canonical_lock = UV_LOCK_PATH.read_bytes()
    lock_path = repository / "uv.lock"
    attributes_path = repository / ".gitattributes"

    git("init")
    git("config", "--local", "core.autocrlf", "true")
    git("config", "--local", "user.name", "Lock Policy Test")
    git("config", "--local", "user.email", "lock-policy-test@example.invalid")
    lock_path.write_bytes(canonical_lock)
    git("add", "uv.lock")
    git("commit", "-m", "Add lock before checkout policy")
    base_commit = git("rev-parse", "HEAD")

    attributes_path.write_text("uv.lock text eol=lf\n", encoding="utf-8")
    git("add", ".gitattributes")
    git("commit", "-m", "Enforce LF lock checkout")
    policy_commit = git("rev-parse", "HEAD")

    git("checkout", "--detach", base_commit)
    lock_path.unlink()
    git("checkout-index", "--", "uv.lock")
    legacy_checkout = lock_path.read_bytes()
    assert b"\r\n" in legacy_checkout

    git("checkout", "--detach", policy_commit)
    assert attributes_path.is_file()
    assert lock_path.read_bytes() == legacy_checkout
    git("status", "--porcelain", "--", "uv.lock")
    assert git("diff", "--", "uv.lock") == ""
    assert git("diff", "--cached", "--", "uv.lock") == ""

    git("rm", "--cached", "--", "uv.lock")
    git("restore", "--source=HEAD", "--staged", "--worktree", "--", "uv.lock")
    assert lock_path.read_bytes() == canonical_lock
    assert git("status", "--porcelain", "--", "uv.lock") == ""


def test_gui_entry_point_targets_existing_main_without_importing_application():
    """Resolve the declared GUI target with AST only, so Tk is never launched."""

    metadata = _project_metadata()
    target = metadata["project"]["gui-scripts"]["simple-georef-gui"]
    assert target == "simple_georef_gui_app.georef_main:main"

    module_name, callable_name = target.split(":", 1)
    package_name, *module_parts = module_name.split(".")
    package_directory = metadata["tool"]["setuptools"]["package-dir"][package_name]
    module_path = PROJECT_ROOT.joinpath(package_directory, *module_parts).with_suffix(".py")
    module_tree = ast.parse(module_path.read_text(encoding="utf-8"), filename=str(module_path))
    assert any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == callable_name
        for node in module_tree.body
    )


def test_legacy_launcher_delegates_to_declared_gui_callable():
    """Keep direct source execution on the intentionally distinct source namespace."""

    launcher_tree = ast.parse(
        (PROJECT_ROOT / "simple_georef_gui.py").read_text(encoding="utf-8"),
        filename="simple_georef_gui.py",
    )
    imports_main = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "code.georef_main"
        and any(alias.name == "main" for alias in node.names)
        for node in launcher_tree.body
    )
    assert imports_main


def test_setuptools_maps_source_directory_to_nonconflicting_installed_namespace():
    """Install ``code/`` as a package name that cannot collide with stdlib ``code``."""

    setuptools = _project_metadata()["tool"]["setuptools"]
    assert setuptools["packages"] == ["simple_georef_gui_app"]
    assert setuptools["package-dir"] == {"simple_georef_gui_app": "code"}
    assert "code" not in setuptools["packages"]


def test_production_modules_use_namespace_independent_relative_imports():
    """Mapped package modules must not import the source-only ``code`` namespace."""

    violations = []
    for module_path in sorted((PROJECT_ROOT / "code").glob("*.py")):
        module_tree = ast.parse(
            module_path.read_text(encoding="utf-8"),
            filename=str(module_path),
        )
        for node in ast.walk(module_tree):
            if isinstance(node, ast.Import):
                if any(alias.name == "code" or alias.name.startswith("code.") for alias in node.names):
                    violations.append((module_path.name, node.lineno))
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module and (
                    node.module == "code" or node.module.startswith("code.")
                ):
                    violations.append((module_path.name, node.lineno))
    assert violations == []


def test_core_requirements_compatibility_file_matches_authoritative_metadata():
    """Prevent the temporary compatibility manifest from contradicting pyproject.toml."""

    metadata = _project_metadata()
    project_dependencies = {
        dependency.split("[", 1)[0]
        .split("<", 1)[0]
        .split(">", 1)[0]
        .split("=", 1)[0]
        .strip()
        .lower()
        for dependency in metadata["project"]["dependencies"]
    }
    legacy_dependencies = _requirement_names(PROJECT_ROOT / "requirements-core.txt")
    assert legacy_dependencies == project_dependencies


def test_package_data_excludes_mutable_state_and_credentials():
    """Package only immutable resources; user state must remain outside package data."""

    package_data = _project_metadata()["tool"]["setuptools"]["package-data"][
        "simple_georef_gui_app"
    ]
    declared_names = {Path(pattern).name for pattern in package_data}
    assert "georef_agol_map.html" in declared_names
    assert "georef_portal_settings.json" in declared_names
    assert "georef_arcgis_oauth_session.json" not in declared_names
    assert "georef_map_picker_state.json" not in declared_names


def test_legacy_pywebview_inputs_match_authoritative_map_extra():
    """Keep usable compatibility manifests aligned with the portable map extra."""

    map_requirements = set(_project_metadata()["project"]["optional-dependencies"]["map"])
    assert map_requirements == {"pywebview>=6,<7"}
    for filename in ("requirements-optional.txt", "requirements-all.txt"):
        requirement_lines = _requirement_lines(PROJECT_ROOT / filename)
        assert "pywebview>=6,<7" in requirement_lines
        assert "pywebview" not in requirement_lines
