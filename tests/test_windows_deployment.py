"""Unit tests for the no-admin ArcGIS Pro Windows deployment helpers."""

import json
import logging
import subprocess
from pathlib import Path

import pytest

from deployment import setup_environment as deployment
from deployment import diagnose_map_picker
from code import georef_map_picker


def _fake_installation(tmp_path, version="3.6.4"):
    install_dir = tmp_path / "ArcGIS" / "Pro"
    source_environment = install_dir / "bin" / "Python" / "envs" / "arcgispro-py3"
    (install_dir / "bin").mkdir(parents=True)
    source_environment.mkdir(parents=True)
    (install_dir / "bin" / "ArcGISPro.exe").touch()
    (source_environment / "python.exe").touch()
    return install_dir, source_environment, {
        "InstallDir": str(install_dir),
        "RealVersion": version,
        "BuildNumber": "60000",
        "PythonCondaRoot": str(install_dir / "bin" / "Python"),
        "PythonCondaEnv": str(tmp_path / "unrelated-user-clone"),
        "registry_source": r"HKLM\SOFTWARE\ESRI\ArcGISPro",
    }


@pytest.mark.parametrize(
    ("version", "expected"),
    [("3.6", "simple-georef-gui-pro36"), ("3.6.4", "simple-georef-gui-pro36")],
)
def test_environment_name_uses_arcgis_major_minor(version, expected):
    assert deployment.environment_name_for_version(version) == expected


def test_environment_name_rejects_unrecognized_version():
    with pytest.raises(deployment.DeploymentError, match="unrecognized"):
        deployment.environment_name_for_version("current")


@pytest.mark.parametrize(
    ("version", "supported"),
    [("3.9.18", False), ("3.10.0", True), ("3.13.7", True), ("unknown", False)],
)
def test_python_version_support_check(version, supported):
    assert deployment.python_version_supported(version) is supported


def test_discovery_uses_installed_default_environment_not_user_clone(tmp_path):
    install_dir, source_environment, record = _fake_installation(tmp_path)

    result = deployment.discover_arcgis_pro(
        records=[record], environ={"LOCALAPPDATA": str(tmp_path / "Local")}
    )

    assert result.install_dir == install_dir.resolve()
    assert result.source_environment == source_environment.resolve()
    assert result.source_python == source_environment.resolve() / "python.exe"
    assert "unrelated-user-clone" not in str(result.source_environment)


def test_discovery_prefers_arcgis_executable_patch_version(monkeypatch, tmp_path):
    _install_dir, _source_environment, record = _fake_installation(tmp_path)
    monkeypatch.setattr(
        deployment, "windows_file_version", lambda _executable: "3.6.4.61234"
    )

    result = deployment.discover_arcgis_pro(records=[record], environ={})

    assert result.version == "3.6.4.61234"
    assert result.build == "61234"


def test_discovery_falls_back_to_conda_arcpy_version(tmp_path):
    install_dir, source_environment, record = _fake_installation(tmp_path)
    record.pop("RealVersion")
    conda_meta = source_environment / "conda-meta"
    conda_meta.mkdir()
    (conda_meta / "arcpy-3.7-py313_1.json").write_text("{}", encoding="utf-8")

    result = deployment.discover_arcgis_pro(records=[record], environ={})

    assert result.install_dir == install_dir.resolve()
    assert result.version == "3.7"


def test_deployment_paths_are_per_user_and_versioned(tmp_path):
    paths = deployment.build_deployment_paths(tmp_path, "3.6.4")

    assert paths.destination_environment == (
        tmp_path.resolve() / "ESRI" / "conda" / "envs" / "simple-georef-gui-pro36"
    )
    assert paths.logs_dir == tmp_path.resolve() / "SimpleGeorefGUI" / "logs"
    assert paths.previous_environment.parent == paths.environments_root


def test_stale_detection_accepts_matching_metadata():
    signature = {
        "arcgis_pro_version": "3.6.4",
        "arcgis_pro_build": "60000",
        "arcgis_pro_install_dir": r"C:\Program Files\ArcGIS\Pro",
        "source_environment": r"C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3",
        "python_version": "3.13.7",
        "source_fingerprint": "abc123",
        "requirements_sha256": "requirements123",
    }
    metadata = {"schema_version": deployment.METADATA_SCHEMA_VERSION, **signature}

    assert deployment.stale_environment_reasons(metadata, signature) == []


@pytest.mark.parametrize(
    ("key", "new_value", "message"),
    [
        ("arcgis_pro_version", "3.7.0", "ArcGIS Pro version changed"),
        ("python_version", "3.14.0", "Python version changed"),
        ("source_fingerprint", "different", "package state changed"),
        ("requirements_sha256", "different", "deployment requirements changed"),
        ("source_environment", r"D:\ArcGIS\env", "template path changed"),
    ],
)
def test_stale_detection_reports_material_changes(key, new_value, message):
    signature = {
        "arcgis_pro_version": "3.6.4",
        "arcgis_pro_build": "60000",
        "arcgis_pro_install_dir": r"C:\Program Files\ArcGIS\Pro",
        "source_environment": r"C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3",
        "python_version": "3.13.7",
        "source_fingerprint": "abc123",
        "requirements_sha256": "requirements123",
    }
    metadata = {"schema_version": deployment.METADATA_SCHEMA_VERSION, **signature}
    signature = {**signature, key: new_value}

    assert any(
        message in reason
        for reason in deployment.stale_environment_reasons(metadata, signature)
    )


def test_metadata_round_trip(tmp_path):
    environment = tmp_path / "simple-georef-gui-pro36"
    environment.mkdir()
    expected = {"schema_version": 1, "python_version": "3.13.7"}

    deployment.write_metadata(environment, expected)

    assert deployment.load_metadata(environment) == expected
    assert not list(environment.glob("*.tmp"))


def test_malformed_metadata_is_treated_as_missing(tmp_path):
    environment = tmp_path / "simple-georef-gui-pro36"
    environment.mkdir()
    deployment.metadata_path(environment).write_text("not JSON", encoding="utf-8")

    assert deployment.load_metadata(environment) is None
    assert deployment.stale_environment_reasons(None, {}) == [
        "deployment metadata is missing or unreadable"
    ]


def test_robocopy_command_copies_data_not_security_descriptors(tmp_path):
    command = deployment.build_robocopy_command(tmp_path / "source", tmp_path / "dest")
    upper = [value.upper() for value in command]

    assert "/COPY:DAT" in upper
    assert "/DCOPY:DAT" in upper
    assert "/XJ" in upper
    assert "/E" in upper
    assert "/SEC" not in upper
    assert "/COPYALL" not in upper
    assert "/MIR" not in upper


def test_copy_accepts_robocopy_success_codes(monkeypatch, tmp_path):
    result = subprocess.CompletedProcess([], 3, "summary", "")
    monkeypatch.setattr(deployment, "run_logged_command", lambda *args, **kwargs: result)

    deployment.copy_environment(
        tmp_path / "source", tmp_path / "destination", logging.getLogger(), dry_run=False
    )


def test_copy_rejects_robocopy_failure_codes(monkeypatch, tmp_path):
    result = subprocess.CompletedProcess([], 8, "failure", "")
    monkeypatch.setattr(deployment, "run_logged_command", lambda *args, **kwargs: result)

    with pytest.raises(deployment.DeploymentError, match="robocopy code 8"):
        deployment.copy_environment(
            tmp_path / "source", tmp_path / "destination", logging.getLogger(), dry_run=False
        )


def test_validate_copied_runtime_detects_prefix_and_source_path_leaks(tmp_path):
    source = tmp_path / "Program Files" / "arcgispro-py3"
    destination = tmp_path / "Local" / "simple-georef-gui-pro36"
    runtime = {
        "executable": str(destination / "python.exe"),
        "prefix": str(destination),
        "purelib": str(destination / "Lib" / "site-packages"),
        "sys_path": [str(destination / "Lib"), str(source / "Lib" / "site-packages")],
    }

    problems = deployment.validate_copied_runtime(destination, source, runtime)

    assert any("template environment" in problem for problem in problems)


def test_validate_copied_runtime_accepts_destination_paths(tmp_path):
    source = tmp_path / "Program Files" / "arcgispro-py3"
    destination = tmp_path / "Local" / "simple-georef-gui-pro36"
    runtime = {
        "executable": str(destination / "python.exe"),
        "prefix": str(destination),
        "purelib": str(destination / "Lib" / "site-packages"),
        "sys_path": [str(destination / "Lib"), str(destination / "Lib" / "site-packages")],
    }

    assert deployment.validate_copied_runtime(destination, source, runtime) == []


def test_pip_command_uses_explicit_interpreter_and_optional_wheelhouse(tmp_path):
    python_executable = tmp_path / "env" / "python.exe"
    wheelhouse = tmp_path / "wheels"
    command = deployment.build_pip_install_command(
        python_executable, ["pyproj", "PyMuPDF"], wheelhouse
    )

    assert command[:5] == [str(python_executable), "-I", "-m", "pip", "install"]
    assert "--no-index" in command
    assert command[command.index("--only-binary") + 1] == ":all:"
    assert "--no-binary" not in command
    assert command[-2:] == ["pyproj", "PyMuPDF"]


def test_managed_requirement_specs_preserve_version_constraints(tmp_path):
    requirements = tmp_path / "requirements-arcgis-pro.txt"
    requirements.write_text(
        "pyproj>=3.7\nPyMuPDF==1.26.0\npywebview<6; python_version >= '3.10'\n",
        encoding="utf-8",
    )

    specifications = deployment.managed_requirement_specs(requirements)

    assert specifications["pyproj"] == "pyproj>=3.7"
    assert specifications["pymupdf"] == "PyMuPDF==1.26.0"
    assert specifications["pywebview"].startswith("pywebview<6")


def test_managed_constraints_require_unique_exact_pins(tmp_path):
    constraints = tmp_path / "constraints.txt"
    constraints.write_text(
        "pythonnet==3.1.0\nclr_loader==0.3.1\nproxy_tools==0.1.0\n",
        encoding="utf-8",
    )

    specifications = deployment.managed_constraint_specs(constraints)

    assert specifications == {
        "pythonnet": "pythonnet==3.1.0",
        "clr-loader": "clr_loader==0.3.1",
        "proxy-tools": "proxy_tools==0.1.0",
    }

    constraints.write_text("pythonnet>=3.1\n", encoding="utf-8")
    with pytest.raises(deployment.DeploymentError, match="exact package pins"):
        deployment.managed_constraint_specs(constraints)


def test_requirements_fingerprint_includes_constraints(tmp_path):
    requirements = tmp_path / "requirements.txt"
    constraints = tmp_path / "constraints.txt"
    requirements.write_text("pywebview==6.2.1\n", encoding="utf-8")
    constraints.write_text("pythonnet==3.1.0\n", encoding="utf-8")
    original = deployment.requirements_fingerprint(requirements, constraints)

    constraints.write_text("pythonnet==3.1.1\n", encoding="utf-8")

    assert deployment.requirements_fingerprint(requirements, constraints) != original


def test_pywebview_pip_policy_allows_only_proxy_tools_source(tmp_path):
    constraints = tmp_path / "constraints.txt"
    command = deployment.build_pip_install_command(
        tmp_path / "python.exe",
        ["pywebview==6.2.1"],
        constraints_path=constraints,
    )

    assert command[command.index("--only-binary") + 1] == ":all:"
    assert command[command.index("--no-binary") + 1] == "proxy_tools"
    assert command[command.index("--constraint") + 1] == str(constraints)


def test_pip_command_can_force_reinstall_failed_import(tmp_path):
    command = deployment.build_pip_install_command(
        tmp_path / "python.exe", ["pyproj>=3.7"], force_reinstall=True
    )

    assert "--force-reinstall" in command
    assert "--no-deps" in command
    assert command[-1] == "pyproj>=3.7"


def test_normal_pip_install_does_not_force_reinstall(tmp_path):
    command = deployment.build_pip_install_command(
        tmp_path / "python.exe", ["pyproj>=3.7"]
    )

    assert "--force-reinstall" not in command
    assert "--no-deps" not in command


def test_reinstall_decision_distinguishes_missing_from_broken_distribution():
    missing = {"checks": [{"key": "pyproj", "ok": False, "version": None}]}
    broken = {"checks": [{"key": "pyproj", "ok": False, "version": "3.7.2"}]}

    assert not deployment.failed_distribution_is_installed("pyproj", missing)
    assert deployment.failed_distribution_is_installed("pyproj", broken)


def test_pip_check_accepts_success_and_unchanged_preexisting_conflict(caplog):
    ok = subprocess.CompletedProcess([], 0, "No broken requirements found.\n", "")
    conflict = subprocess.CompletedProcess([], 1, "legacy 1 requires old, but new is installed.\n", "")

    deployment.evaluate_pip_check(conflict, ok, logging.getLogger())
    deployment.evaluate_pip_check(conflict, conflict, logging.getLogger())


def test_pip_check_rejects_new_conflict():
    before = subprocess.CompletedProcess([], 0, "No broken requirements found.\n", "")
    after = subprocess.CompletedProcess([], 1, "pywebview has requirement missing.\n", "")

    with pytest.raises(deployment.DeploymentError, match="introduced or changed"):
        deployment.evaluate_pip_check(before, after, logging.getLogger())


def test_optional_feature_failures_do_not_block_core_launch():
    report = {
        "checks": [
            {"key": "python", "ok": True},
            {"key": "tkinter", "ok": True},
            {"key": "numpy", "ok": True},
            {"key": "pillow", "ok": True},
            {"key": "pyproj", "ok": True},
            {"key": "pywebview", "ok": False},
            {"key": "arcpy", "ok": False},
        ]
    }

    assert deployment.validate_environment_report(report) == []


def test_write_access_probe_cleans_up(tmp_path):
    target = tmp_path / "new" / "directory"

    ok, error = deployment.test_write_access(target)

    assert ok is True
    assert error is None
    assert list(target.iterdir()) == []


def test_logging_creates_user_log_and_redacts_secrets(tmp_path):
    logger, log_path = deployment.configure_logging(tmp_path, "test")
    logger.info("https://user:password@example.com/?access_token=secret-token")
    for handler in logger.handlers:
        handler.flush()
        handler.close()
    logger.handlers.clear()

    contents = log_path.read_text(encoding="utf-8")
    assert log_path.parent == tmp_path / deployment.APP_NAME / "logs"
    assert "password" not in contents
    assert "secret-token" not in contents


def test_interrupted_repair_restores_previous_environment(tmp_path):
    paths = deployment.build_deployment_paths(tmp_path, "3.6.4")
    paths.destination_environment.mkdir(parents=True)
    (paths.destination_environment / "incomplete.txt").touch()
    paths.previous_environment.mkdir()
    (paths.previous_environment / "working.txt").touch()

    deployment.recover_interrupted_replacement(
        paths, logging.getLogger(), dry_run=False
    )

    assert (paths.destination_environment / "working.txt").is_file()
    assert not (paths.destination_environment / "incomplete.txt").exists()
    assert not paths.previous_environment.exists()


def test_repair_and_reset_command_line_modes_are_supported():
    assert deployment.build_parser().parse_args(["--repair"]).repair is True
    assert (
        deployment.build_parser()
        .parse_args(["--reset-environment"])
        .reset_environment
        is True
    )
    assert (
        deployment.build_parser()
        .parse_args(["--diagnose-map-picker"])
        .diagnose_map_picker
        is True
    )


def test_fast_launch_path_requires_current_metadata_and_no_repair():
    assert deployment.should_use_fast_launch_path(
        force_rebuild=False, stale_reasons=[]
    )
    assert not deployment.should_use_fast_launch_path(
        force_rebuild=True, stale_reasons=[]
    )
    assert not deployment.should_use_fast_launch_path(
        force_rebuild=False, stale_reasons=["requirements changed"]
    )
    assert "arcpy" not in deployment.FAST_LAUNCH_CHECKS
    assert "arcgis" not in deployment.FAST_LAUNCH_CHECKS
    assert "gdal" not in deployment.FAST_LAUNCH_CHECKS


def test_diagnose_uses_full_environment_verification():
    setup_source = Path("deployment/setup_environment.py").read_text(encoding="utf-8")
    diagnose_branch = setup_source.split("    if args.diagnose:", 1)[1].split(
        "    if args.dry_run:", 1
    )[0]

    assert "only=None" in diagnose_branch
    assert "only=FAST_LAUNCH_CHECKS" not in diagnose_branch


def test_dry_run_copy_never_invokes_robocopy(monkeypatch, tmp_path):
    monkeypatch.setattr(
        deployment,
        "run_logged_command",
        lambda *args, **kwargs: pytest.fail("dry-run invoked a command"),
    )

    deployment.copy_environment(
        tmp_path / "source",
        tmp_path / "destination",
        logging.getLogger(),
        dry_run=True,
    )


def test_delete_guard_rejects_paths_outside_managed_root(tmp_path):
    root = tmp_path / "ESRI" / "conda" / "envs"

    with pytest.raises(deployment.DeploymentError, match="unexpected path"):
        deployment.assert_managed_environment_path(tmp_path / "other" / "data", root)
    with pytest.raises(deployment.DeploymentError, match="unexpected environment name"):
        deployment.assert_managed_environment_path(root / "arcgispro-py3", root)


def test_redaction_hides_url_credentials_and_tokens():
    value = (
        "https://user:secret@example.com/simple?access_token=abc123&api_key=xyz "
        "Authorization: Bearer token-value"
    )

    redacted = deployment.redact_text(value)

    assert "secret" not in redacted
    assert "abc123" not in redacted
    assert "xyz" not in redacted
    assert "token-value" not in redacted


def test_map_picker_redaction_hides_tokens():
    value = (
        "https://example.test/?access_token=secret&client_secret=hidden "
        "Authorization: Bearer token-value {'refresh_token': 'json-value'}"
    )

    redacted = georef_map_picker.redact_diagnostic_text(value)

    assert "access_token=secret" not in redacted
    assert "client_secret=hidden" not in redacted
    assert "token-value" not in redacted
    assert "json-value" not in redacted


def test_map_picker_log_is_created_under_local_app_data(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    log_path = georef_map_picker.create_map_picker_log_path()

    assert log_path.is_file()
    assert log_path.parent == tmp_path / "SimpleGeorefGUI" / "logs"


def test_map_picker_diagnostic_metadata_gathering(monkeypatch):
    monkeypatch.setattr(diagnose_map_picker, "distribution_versions", lambda: {"pywebview": "6.2.1"})
    monkeypatch.setattr(diagnose_map_picker, "webview2_registry_records", lambda: [{"version": "1.2.3"}])
    monkeypatch.setattr(diagnose_map_picker.importlib, "import_module", lambda _name: object())

    metadata = diagnose_map_picker.gather_diagnostic_metadata()

    assert metadata["packages"]["pywebview"] == "6.2.1"
    assert metadata["clr_loads"] is True
    assert metadata["edgechromium_imports"] is True
    assert metadata["webview2_available"] is True
    assert metadata["webview2_registry"] == [{"version": "1.2.3"}]


def test_launcher_registry_queries_do_not_use_quoted_pipeline_bootstrap():
    launcher = Path("Run SimpleGeorefGUI.bat").read_text(encoding="utf-8")

    assert "findstr.exe" not in launcher
    assert "tokens=1,2,*" in launcher
    assert "reg.exe query" in launcher


def test_pymupdf_uses_modern_import_name():
    actions = Path("code/georef_actions.py").read_text(encoding="utf-8")
    verifier = Path("deployment/verify_environment.py").read_text(encoding="utf-8")

    assert 'find_spec("pymupdf")' in actions
    assert 'import_module("pymupdf")' in actions
    assert '"pymupdf", "PyMuPDF", "pymupdf"' in verifier
    assert 'find_spec("fitz")' not in actions
    assert "fitz" not in actions


def test_requirement_manifests_require_modern_pymupdf():
    for requirements_path in (
        Path("requirements-core.txt"),
        Path("requirements-all.txt"),
        Path("requirements-arcgis-pro.txt"),
    ):
        requirements = requirements_path.read_text(encoding="utf-8")
        assert "PyMuPDF>=1.24.3" in requirements


def test_arcgis_requirements_contain_only_managed_addons():
    requirements_path = Path("requirements-arcgis-pro.txt")
    requirements = requirements_path.read_text(encoding="utf-8")
    packages = {
        deployment.requirement_name(line.strip())
        for line in requirements.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }

    assert packages == {
        deployment.requirement_name(value)
        for value in deployment.MANAGED_ADDONS.values()
    }
    assert deployment.managed_requirement_specs(requirements_path)["pywebview"] == (
        "pywebview==6.2.1"
    )


def test_arcgis_constraints_pin_supported_map_picker_chain():
    constraints = deployment.managed_constraint_specs(
        Path("deployment/constraints-arcgis-pro.txt")
    )

    assert constraints["pythonnet"] == "pythonnet==3.1.0"
    assert constraints["clr-loader"] == "clr_loader==0.3.1"
    assert constraints["proxy-tools"] == "proxy_tools==0.1.0"
