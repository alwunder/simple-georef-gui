"""Build and installed-package contract tests for project metadata."""

import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
INSTALLED_PACKAGE = "simple_georef_gui_app"
MUTABLE_STATE_NAMES = {
    "georef_arcgis_oauth_session.json",
    "georef_map_picker_state.json",
}


def _clean_subprocess_environment(python_path):
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(str(path) for path in python_path)
    return environment


@pytest.fixture(scope="session")
def built_wheel(tmp_path_factory):
    """Build from a disposable source copy so setuptools cannot dirty the checkout."""

    work_directory = tmp_path_factory.mktemp("installed-package-build")
    source_directory = work_directory / "source"
    shutil.copytree(
        PROJECT_ROOT,
        source_directory,
        ignore=shutil.ignore_patterns(
            ".git",
            ".venv",
            ".idea",
            "__pycache__",
            ".pytest_cache",
            "*.pyc",
            "build",
            "dist",
            "*.egg-info",
        ),
    )
    wheel_directory = work_directory / "wheel"
    wheel_directory.mkdir()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "--wheel-dir",
            str(wheel_directory),
            str(source_directory),
        ],
        cwd=work_directory,
        check=True,
        capture_output=True,
        text=True,
    )
    wheels = list(wheel_directory.glob("*.whl"))
    assert len(wheels) == 1
    return wheels[0]


@pytest.fixture(scope="session")
def installed_package(tmp_path_factory, built_wheel):
    """Install the wheel to an isolated target outside the source checkout."""

    install_directory = tmp_path_factory.mktemp("installed-package-target")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-deps",
            "--target",
            str(install_directory),
            str(built_wheel),
        ],
        cwd=install_directory.parent,
        check=True,
        capture_output=True,
        text=True,
    )
    return install_directory


def _literal_asset_names(module_path):
    module_tree = ast.parse(module_path.read_text(encoding="utf-8"), filename=str(module_path))
    return {
        node.args[0].value
        for node in ast.walk(module_tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "asset_path"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    }


def test_wheel_contains_only_intended_top_level_material(built_wheel):
    """The distribution exposes only the mapped app package and dist-info."""

    with zipfile.ZipFile(built_wheel) as wheel_archive:
        names = set(wheel_archive.namelist())
        top_level_names = {name.split("/", 1)[0] for name in names}

    assert INSTALLED_PACKAGE in top_level_names
    assert "code" not in top_level_names
    assert all(
        top_name == INSTALLED_PACKAGE or top_name.endswith(".dist-info")
        for top_name in top_level_names
    )
    for excluded_component in ("tests", "docs", "deployment", "snippets", ".idea"):
        assert not any(excluded_component in Path(name).parts for name in names)
    assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
    assert not any(Path(name).name in MUTABLE_STATE_NAMES for name in names)


def test_wheel_includes_modules_and_all_declared_immutable_resources(built_wheel):
    """Package data and each runtime-referenced asset must be present in the wheel."""

    expected_assets = set()
    for module_name in ("georef_main.py", "georef_menus.py"):
        expected_assets.update(_literal_asset_names(PROJECT_ROOT / "code" / module_name))

    with zipfile.ZipFile(built_wheel) as wheel_archive:
        names = set(wheel_archive.namelist())

    expected_modules = {
        f"{INSTALLED_PACKAGE}/{module_path.name}"
        for module_path in (PROJECT_ROOT / "code").glob("*.py")
    }
    assert expected_modules <= names
    assert {
        f"{INSTALLED_PACKAGE}/assets/{asset_name}" for asset_name in expected_assets
    } <= names
    assert f"{INSTALLED_PACKAGE}/georef_agol_map.html" in names
    assert f"{INSTALLED_PACKAGE}/georef_portal_settings.json" in names


def test_installed_entry_point_loads_from_arbitrary_working_directory(
    tmp_path,
    installed_package,
):
    """Prove the wheel's entry-point target loads without importing source-tree ``code``."""

    expected_assets = set()
    for module_name in ("georef_main.py", "georef_menus.py"):
        expected_assets.update(_literal_asset_names(PROJECT_ROOT / "code" / module_name))

    script = """
import importlib.metadata
import importlib.util
import json
from pathlib import Path
from simple_georef_gui_app.georef_resources import asset_path

install_directory = Path({install_directory!r})
asset_names = {asset_names!r}
app_spec = importlib.util.find_spec("simple_georef_gui_app")
stdlib_code_spec = importlib.util.find_spec("code")
distribution = next(
    distribution
    for distribution in importlib.metadata.distributions(path=[str(install_directory)])
    if distribution.metadata["Name"] == "simple-georef-gui"
)
entry_point = next(
    entry_point
    for entry_point in distribution.entry_points
    if entry_point.group == "gui_scripts" and entry_point.name == "simple-georef-gui"
)
loaded = entry_point.load()
package_directory = Path(app_spec.submodule_search_locations[0])
print(json.dumps({{
    "app_origin": app_spec.origin,
    "app_package_directory": str(package_directory),
    "code_origin": stdlib_code_spec.origin,
    "code_is_package": stdlib_code_spec.submodule_search_locations is not None,
    "entry_value": entry_point.value,
    "loaded_module": loaded.__module__,
    "loaded_name": loaded.__name__,
    "assets_exist": {{name: asset_path(name).is_file() for name in asset_names}},
    "html_exists": (package_directory / "georef_agol_map.html").is_file(),
    "settings_exists": (package_directory / "georef_portal_settings.json").is_file(),
}}))
""".format(
        install_directory=str(installed_package),
        asset_names=sorted(expected_assets),
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=_clean_subprocess_environment([installed_package]),
        check=True,
        capture_output=True,
        text=True,
    )
    evidence = json.loads(result.stdout)
    assert Path(evidence["app_package_directory"]).resolve() == installed_package.resolve() / INSTALLED_PACKAGE
    assert Path(evidence["code_origin"]).name == "code.py"
    assert evidence["code_is_package"] is False
    assert evidence["entry_value"] == "simple_georef_gui_app.georef_main:main"
    assert evidence["loaded_module"] == "simple_georef_gui_app.georef_main"
    assert evidence["loaded_name"] == "main"
    assert evidence["assets_exist"] and all(evidence["assets_exist"].values())
    assert evidence["html_exists"] is True
    assert evidence["settings_exists"] is True


def test_source_tree_resources_resolve_from_arbitrary_working_directory(tmp_path):
    """The same module-relative resource logic must remain valid for ``code/``."""

    expected_assets = set()
    for module_name in ("georef_main.py", "georef_menus.py"):
        expected_assets.update(_literal_asset_names(PROJECT_ROOT / "code" / module_name))

    script = """
import json
from code.georef_resources import asset_path, package_resource_path

asset_names = {asset_names!r}
print(json.dumps({{
    "assets": {{name: asset_path(name).is_file() for name in asset_names}},
    "html": package_resource_path("georef_agol_map.html").is_file(),
    "settings": package_resource_path("georef_portal_settings.json").is_file(),
}}))
""".format(asset_names=sorted(expected_assets))
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=_clean_subprocess_environment([PROJECT_ROOT]),
        check=True,
        capture_output=True,
        text=True,
    )
    evidence = json.loads(result.stdout)
    assert evidence["assets"] and all(evidence["assets"].values())
    assert evidence["html"] is True
    assert evidence["settings"] is True


def test_installed_mutable_state_uses_user_data_directory(
    tmp_path,
    installed_package,
):
    """Installed execution must not write state or credentials into site-packages."""

    user_data_directory = tmp_path / "user-data"
    script = """
import json
import os
from pathlib import Path
from simple_georef_gui_app import georef_map_picker
from simple_georef_gui_app.georef_actions import GeoRefActions, ReferencePointDialog
from simple_georef_gui_app.georef_resources import user_data_path

georef_map_picker._save_state({"zoom": 4})
settings_dialog = object.__new__(ReferencePointDialog)
settings_dialog._load_map_picker_settings()
actions = object.__new__(GeoRefActions)
saved = actions._save_arcgis_oauth_cache(
    {"sso": {"access_token": "test-only"}, "direct": {}}
)
assert saved is True
print(json.dumps({
    "state_path": str(georef_map_picker._STATE_PATH),
    "oauth_path": actions._arcgis_oauth_cache_path(),
    "settings_path": str(user_data_path("georef_portal_settings.json")),
}))
"""
    environment = _clean_subprocess_environment([installed_package])
    environment["SIMPLE_GEOREF_GUI_DATA_DIR"] = str(user_data_directory)
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    evidence = json.loads(result.stdout)
    assert Path(evidence["state_path"]).parent == user_data_directory
    assert Path(evidence["oauth_path"]).parent == user_data_directory
    assert Path(evidence["settings_path"]).parent == user_data_directory
    assert (user_data_directory / "georef_portal_settings.json").is_file()
    assert (user_data_directory / "georef_map_picker_state.json").is_file()
    assert (user_data_directory / "georef_arcgis_oauth_session.json").is_file()
    package_directory = installed_package / INSTALLED_PACKAGE
    assert not (package_directory / "georef_map_picker_settings.json").exists()
    assert not (package_directory / "georef_map_picker_state.json").exists()
    assert not (package_directory / "georef_arcgis_oauth_session.json").exists()
