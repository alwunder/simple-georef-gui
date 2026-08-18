"""Prepare and launch SimpleGeorefGUI from a per-user ArcGIS Pro environment.

This bootstrap intentionally uses only the Python standard library. It is run
by ArcGIS Pro's installed Python, which is treated as a read-only template.
"""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence, Union


APP_NAME = "SimpleGeorefGUI"
DEPLOYMENT_VERSION = "1.1.0"
METADATA_SCHEMA_VERSION = 1
ENVIRONMENT_PREFIX = "simple-georef-gui-pro"
METADATA_FILENAME = ".simple-georef-gui-deployment.json"
BUILD_MARKER_FILENAME = ".simple-georef-gui-building"
MANAGED_ADDONS = {
    "pyproj": "pyproj",
    "pymupdf": "PyMuPDF",
    "pywebview": "pywebview",
}
REQUIRED_MANAGED_ADDONS = {"pyproj"}
CONSTRAINTS_FILENAME = "constraints-arcgis-pro.txt"
PYWEBVIEW_SOURCE_PACKAGES = ("proxy_tools",)
PACKAGE_SNAPSHOT_DISTRIBUTIONS = (
    "pyproj",
    "PyMuPDF",
    "pywebview",
    "pythonnet",
    "clr_loader",
    "proxy_tools",
    "bottle",
    "typing_extensions",
    "cffi",
    "pycparser",
    "certifi",
)
BASELINE_COPY_CHECKS = (
    "python",
    "tkinter",
    "numpy",
    "pillow",
    "arcpy",
    "arcgis",
    "gdal",
)
BASELINE_REQUIRED_CHECKS = {"python", "tkinter", "numpy", "pillow"}
FAST_LAUNCH_CHECKS = (
    "python",
    "tkinter",
    "numpy",
    "pillow",
    "pyproj",
    "pymupdf",
    "pywebview",
)
SECRET_QUERY_NAMES = (
    "access_token",
    "refresh_token",
    "token",
    "password",
    "passwd",
    "client_secret",
    "api_key",
)


class DeploymentError(RuntimeError):
    """A setup problem that should be presented without a traceback."""


class EnvironmentBusyError(DeploymentError):
    """The per-user environment is in use by another launcher process."""


class ApplicationLaunchError(DeploymentError):
    """Setup succeeded, but the GUI process could not start or exited abnormally."""


@dataclass(frozen=True)
class ArcGISInstallation:
    """A validated ArcGIS Pro installation and its default Python template."""

    install_dir: Path
    version: str
    build: Optional[str]
    source_environment: Path
    source_python: Path
    registry_source: Optional[str] = None


@dataclass(frozen=True)
class DeploymentPaths:
    """Writable per-user paths used by the deployment manager."""

    local_app_data: Path
    control_root: Path
    logs_dir: Path
    locks_dir: Path
    environments_root: Path
    environment_name: str
    destination_environment: Path
    previous_environment: Path
    lock_file: Path


def redact_text(value: object) -> str:
    """Remove common credential forms before text reaches a diagnostic log."""

    text = str(value)
    text = re.sub(r"(?i)(https?://)([^/@\s:]+):([^/@\s]+)@", r"\1***:***@", text)
    names = "|".join(re.escape(name) for name in SECRET_QUERY_NAMES)
    text = re.sub(
        rf"(?i)([?&](?:{names})=)[^&\s]+",
        lambda match: f"{match.group(1)}***",
        text,
    )
    text = re.sub(r"(?i)(authorization\s*:\s*bearer\s+)[^\s]+", r"\1***", text)
    return text


class RedactingFormatter(logging.Formatter):
    """Format log records after applying credential redaction."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_text(super().format(record))


def configure_logging(local_app_data: Path, mode: str) -> tuple[logging.Logger, Path]:
    """Create a per-run setup log, falling back to the user's temp directory."""

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    preferred_dir = local_app_data / APP_NAME / "logs"
    candidates = (preferred_dir, Path(tempfile.gettempdir()) / APP_NAME / "logs")
    last_error: Optional[OSError] = None
    for logs_dir in candidates:
        try:
            logs_dir.mkdir(parents=True, exist_ok=True)
            log_path = logs_dir / f"{mode}-{stamp}-{os.getpid()}.log"
            handler = logging.FileHandler(log_path, encoding="utf-8")
            break
        except OSError as exc:
            last_error = exc
    else:
        raise DeploymentError(
            f"A diagnostic log could not be created: {last_error}"
        ) from last_error

    handler.setFormatter(
        RedactingFormatter("%(asctime)s %(levelname)s %(message)s")
    )
    logger = logging.getLogger(f"simple_georef_deployment.{os.getpid()}")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    return logger, log_path


def _read_registry_records() -> list[dict[str, str]]:
    """Read ArcGIS Pro installation values from machine and user registry views."""

    if os.name != "nt":
        return []
    import winreg

    records: list[dict[str, str]] = []
    locations = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\ESRI\ArcGISPro", "HKLM"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\ESRI\ArcGISPro", "HKCU"),
    )
    views = (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY)
    value_names = (
        "InstallDir",
        "Version",
        "RealVersion",
        "BuildNumber",
        "PythonCondaRoot",
        "PythonCondaEnv",
    )
    for hive, key_name, hive_label in locations:
        for view in views:
            try:
                key = winreg.OpenKey(hive, key_name, 0, winreg.KEY_READ | view)
            except OSError:
                continue
            with key:
                record: dict[str, str] = {
                    "registry_source": f"{hive_label}\\{key_name}"
                }
                for value_name in value_names:
                    try:
                        value, _kind = winreg.QueryValueEx(key, value_name)
                    except OSError:
                        continue
                    if value is not None:
                        record[value_name] = str(value)
                records.append(record)
    return records


def _version_from_conda_metadata(source_environment: Path) -> Optional[str]:
    conda_meta = source_environment / "conda-meta"
    if not conda_meta.is_dir():
        return None
    versions: list[tuple[int, ...]] = []
    original: dict[tuple[int, ...], str] = {}
    for record in conda_meta.glob("arcpy-[0-9]*.json"):
        match = re.match(r"arcpy-(\d+(?:\.\d+)+)-", record.name, re.IGNORECASE)
        if not match:
            continue
        parts = tuple(int(part) for part in match.group(1).split("."))
        versions.append(parts)
        original[parts] = match.group(1)
    return original[max(versions)] if versions else None


def windows_file_version(executable: Path) -> Optional[str]:
    """Read a Windows executable's four-part file version using the Win32 API."""

    if os.name != "nt" or not executable.is_file():
        return None
    import ctypes
    from ctypes import wintypes

    class VSFixedFileInfo(ctypes.Structure):
        _fields_ = (
            ("dwSignature", wintypes.DWORD),
            ("dwStrucVersion", wintypes.DWORD),
            ("dwFileVersionMS", wintypes.DWORD),
            ("dwFileVersionLS", wintypes.DWORD),
            ("dwProductVersionMS", wintypes.DWORD),
            ("dwProductVersionLS", wintypes.DWORD),
            ("dwFileFlagsMask", wintypes.DWORD),
            ("dwFileFlags", wintypes.DWORD),
            ("dwFileOS", wintypes.DWORD),
            ("dwFileType", wintypes.DWORD),
            ("dwFileSubtype", wintypes.DWORD),
            ("dwFileDateMS", wintypes.DWORD),
            ("dwFileDateLS", wintypes.DWORD),
        )

    version_api = ctypes.windll.version
    version_api.GetFileVersionInfoSizeW.argtypes = (
        wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    version_api.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version_api.GetFileVersionInfoW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    )
    version_api.GetFileVersionInfoW.restype = wintypes.BOOL
    version_api.VerQueryValueW.argtypes = (
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.UINT),
    )
    version_api.VerQueryValueW.restype = wintypes.BOOL

    unused_handle = wintypes.DWORD()
    size = version_api.GetFileVersionInfoSizeW(
        str(executable), ctypes.byref(unused_handle)
    )
    if not size:
        return None
    buffer = ctypes.create_string_buffer(size)
    if not version_api.GetFileVersionInfoW(str(executable), 0, size, buffer):
        return None
    value_pointer = ctypes.c_void_p()
    value_length = wintypes.UINT()
    if not version_api.VerQueryValueW(
        buffer, "\\", ctypes.byref(value_pointer), ctypes.byref(value_length)
    ):
        return None
    info = ctypes.cast(value_pointer, ctypes.POINTER(VSFixedFileInfo)).contents
    if info.dwSignature != 0xFEEF04BD:
        return None
    parts = (
        info.dwFileVersionMS >> 16,
        info.dwFileVersionMS & 0xFFFF,
        info.dwFileVersionLS >> 16,
        info.dwFileVersionLS & 0xFFFF,
    )
    return ".".join(str(part) for part in parts)


def _candidate_install_dirs(
    records: Sequence[Mapping[str, str]], environ: Mapping[str, str]
) -> Iterable[tuple[Path, Optional[Mapping[str, str]]]]:
    seen: set[str] = set()
    for record in records:
        install_dir = record.get("InstallDir")
        if install_dir:
            candidate = Path(os.path.expandvars(install_dir)).expanduser()
            key = os.path.normcase(os.path.abspath(candidate))
            if key not in seen:
                seen.add(key)
                yield candidate, record

    roots = [
        environ.get("ProgramW6432"),
        environ.get("ProgramFiles"),
        environ.get("LOCALAPPDATA"),
    ]
    suffixes = (Path("ArcGIS/Pro"), Path("Programs/ArcGIS/Pro"))
    for root in roots:
        if not root:
            continue
        for suffix in suffixes:
            candidate = Path(root) / suffix
            key = os.path.normcase(os.path.abspath(candidate))
            if key not in seen:
                seen.add(key)
                yield candidate, None


def discover_arcgis_pro(
    records: Optional[Sequence[Mapping[str, str]]] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> ArcGISInstallation:
    """Find ArcGIS Pro without honoring a user's selected conda clone."""

    environ = os.environ if environ is None else environ
    records = list(records) if records is not None else _read_registry_records()
    examined: list[str] = []
    for install_dir, record in _candidate_install_dirs(records, environ):
        install_dir = install_dir.resolve(strict=False)
        examined.append(str(install_dir))
        arcgis_executable = install_dir / "bin" / "ArcGISPro.exe"
        python_root = install_dir / "bin" / "Python"
        if record and record.get("PythonCondaRoot"):
            registry_python_root = Path(
                os.path.expandvars(record["PythonCondaRoot"])
            ).resolve(strict=False)
            try:
                registry_python_root.relative_to(install_dir)
            except ValueError:
                pass
            else:
                python_root = registry_python_root

        source_environment = python_root / "envs" / "arcgispro-py3"
        source_python = source_environment / "python.exe"
        if not (arcgis_executable.is_file() and source_python.is_file()):
            continue

        file_version = windows_file_version(arcgis_executable)
        version = file_version or ""
        build = None
        registry_source = None
        if record:
            version = version or record.get("RealVersion") or record.get("Version") or ""
            build = record.get("BuildNumber")
            registry_source = record.get("registry_source")
        version = version or _version_from_conda_metadata(source_environment) or ""
        if file_version:
            file_version_parts = file_version.split(".")
            if len(file_version_parts) >= 4:
                build = file_version_parts[3]
        if not re.match(r"^\d+\.\d+", version):
            continue
        return ArcGISInstallation(
            install_dir=install_dir,
            version=version,
            build=build,
            source_environment=source_environment,
            source_python=source_python,
            registry_source=registry_source,
        )

    detail = ", ".join(examined) if examined else "no registry or standard paths"
    raise DeploymentError(
        "SimpleGeorefGUI could not find ArcGIS Pro on this computer.\n\n"
        "ArcGIS Pro must be installed before SimpleGeorefGUI can be configured. "
        f"Locations checked: {detail}"
    )


def environment_name_for_version(version: str) -> str:
    """Return a stable per-major/minor environment name, such as pro36."""

    match = re.match(r"^(\d+)\.(\d+)", version.strip())
    if not match:
        raise DeploymentError(f"ArcGIS Pro reported an unrecognized version: {version!r}")
    return f"{ENVIRONMENT_PREFIX}{match.group(1)}{match.group(2)}"


def python_version_supported(version: str) -> bool:
    """Return whether the ArcGIS Python can parse the current application code."""

    match = re.match(r"^(\d+)\.(\d+)", version.strip())
    return bool(match and (int(match.group(1)), int(match.group(2))) >= (3, 10))


def build_deployment_paths(
    local_app_data: Path, arcgis_version: str
) -> DeploymentPaths:
    """Construct all user-writable deployment paths."""

    local_app_data = Path(local_app_data).resolve(strict=False)
    environment_name = environment_name_for_version(arcgis_version)
    environments_root = local_app_data / "ESRI" / "conda" / "envs"
    destination = environments_root / environment_name
    return DeploymentPaths(
        local_app_data=local_app_data,
        control_root=local_app_data / APP_NAME,
        logs_dir=local_app_data / APP_NAME / "logs",
        locks_dir=local_app_data / APP_NAME / "locks",
        environments_root=environments_root,
        environment_name=environment_name,
        destination_environment=destination,
        previous_environment=environments_root / f".{environment_name}.previous",
        lock_file=local_app_data / APP_NAME / "locks" / f"{environment_name}.lock",
    )


def canonical_path(path: Union[Path, str]) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def path_is_within(path: Union[Path, str], parent: Union[Path, str]) -> bool:
    """Return whether path is parent itself or a descendant, case-insensitively."""

    try:
        return os.path.commonpath((canonical_path(path), canonical_path(parent))) == canonical_path(parent)
    except ValueError:
        return False


def source_environment_fingerprint(source_environment: Path) -> str:
    """Fingerprint runtime records that change when ArcGIS Pro patches Python."""

    digest = hashlib.sha256()
    paths = [source_environment / "python.exe"]
    conda_meta = source_environment / "conda-meta"
    if conda_meta.is_dir():
        paths.extend(sorted(conda_meta.glob("*.json"), key=lambda item: item.name.lower()))
    for path in paths:
        try:
            stat = path.stat()
        except OSError as exc:
            raise DeploymentError(f"Could not inspect ArcGIS Pro file {path}: {exc}") from exc
        relative = path.relative_to(source_environment)
        digest.update(str(relative).lower().encode("utf-8", errors="replace"))
        digest.update(str(stat.st_size).encode("ascii"))
        digest.update(str(stat.st_mtime_ns).encode("ascii"))
    return digest.hexdigest()


def requirements_fingerprint(
    requirements_path: Path, constraints_path: Optional[Path] = None
) -> str:
    """Fingerprint the managed requirements and their critical constraints."""

    digest = hashlib.sha256()
    for path in (requirements_path, constraints_path):
        if path is None:
            continue
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise DeploymentError(f"Could not read {path}: {exc}") from exc
        digest.update(path.name.encode("utf-8", errors="replace"))
        digest.update(b"\0")
        digest.update(data)
        digest.update(b"\0")
    return digest.hexdigest()


def requirement_name(specification: str) -> str:
    """Return a normalized distribution name from a requirement or constraint."""

    match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", specification.strip())
    return re.sub(r"[-_.]+", "-", match.group(1)).lower() if match else ""


def managed_requirement_specs(requirements_path: Path) -> dict[str, str]:
    """Return each managed add-on's complete requirement specification."""

    try:
        lines = requirements_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise DeploymentError(f"Could not read {requirements_path}: {exc}") from exc

    expected_names = {
        requirement_name(distribution): key
        for key, distribution in MANAGED_ADDONS.items()
    }
    specifications: dict[str, str] = {}
    for line in lines:
        specification = line.strip()
        if not specification or specification.startswith("#"):
            continue
        normalized_name = requirement_name(specification)
        key = expected_names.get(normalized_name)
        if key is None:
            raise DeploymentError(
                f"Unsupported entry in {requirements_path}: {specification}"
            )
        if key in specifications:
            raise DeploymentError(
                f"Duplicate requirement for {MANAGED_ADDONS[key]} in {requirements_path}."
            )
        specifications[key] = specification

    missing = [MANAGED_ADDONS[key] for key in MANAGED_ADDONS if key not in specifications]
    if missing:
        raise DeploymentError(
            f"Managed requirements are missing from {requirements_path}: "
            + ", ".join(missing)
        )
    return specifications


def managed_constraint_specs(constraints_path: Path) -> dict[str, str]:
    """Read unique, exact pins from the deployment constraints file."""

    try:
        lines = constraints_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise DeploymentError(f"Could not read {constraints_path}: {exc}") from exc

    specifications: dict[str, str] = {}
    for line in lines:
        specification = line.strip()
        if not specification or specification.startswith("#"):
            continue
        name = requirement_name(specification)
        if not name or "==" not in specification:
            raise DeploymentError(
                f"Deployment constraints must use exact package pins: {specification}"
            )
        if name in specifications:
            raise DeploymentError(
                f"Duplicate constraint for {name} in {constraints_path}."
            )
        specifications[name] = specification
    return specifications


def build_robocopy_command(source: Path, destination: Path) -> list[str]:
    """Build a data-only recursive copy command that excludes junctions."""

    return [
        "robocopy.exe",
        str(source),
        str(destination),
        "/E",
        "/COPY:DAT",
        "/DCOPY:DAT",
        "/R:1",
        "/W:1",
        "/XJ",
        "/NFL",
        "/NDL",
        "/NP",
    ]


def clean_subprocess_environment() -> dict[str, str]:
    """Avoid global/user Python settings while retaining Windows runtime paths."""

    environment = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP"):
        environment.pop(name, None)
    environment["PYTHONNOUSERSITE"] = "1"
    environment["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    environment["PIP_NO_INPUT"] = "1"
    return environment


def run_logged_command(
    command: Sequence[str],
    logger: logging.Logger,
    *,
    timeout: Optional[int] = None,
    cwd: Optional[Path] = None,
) -> subprocess.CompletedProcess[str]:
    """Run a command and place its sanitized output in the diagnostic log."""

    logger.info("Command: %s", subprocess.list2cmdline(list(command)))
    completed = subprocess.run(
        list(command),
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        cwd=str(cwd) if cwd else None,
        env=clean_subprocess_environment(),
    )
    if completed.stdout.strip():
        logger.info("stdout:\n%s", completed.stdout.rstrip())
    if completed.stderr.strip():
        logger.info("stderr:\n%s", completed.stderr.rstrip())
    logger.info("Exit code: %s", completed.returncode)
    return completed


def inspect_python_runtime(
    python_executable: Path, logger: logging.Logger, timeout: int = 60
) -> dict:
    """Inspect a Python executable without relying on activation or PATH."""

    inspection_code = """
import json, platform, site, sys, sysconfig
print(json.dumps({
    "executable": sys.executable,
    "prefix": sys.prefix,
    "base_prefix": sys.base_prefix,
    "version": platform.python_version(),
    "sys_path": sys.path,
    "purelib": sysconfig.get_paths().get("purelib"),
    "site_packages": site.getsitepackages(),
}))
"""
    try:
        completed = run_logged_command(
            [str(python_executable), "-I", "-c", inspection_code],
            logger,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DeploymentError(f"Could not run {python_executable}: {exc}") from exc
    if completed.returncode != 0:
        raise DeploymentError(
            f"Python at {python_executable} exited with code {completed.returncode}."
        )
    try:
        return json.loads(completed.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise DeploymentError(
            f"Python at {python_executable} returned an unreadable runtime report."
        ) from exc


def validate_copied_runtime(
    destination_environment: Path,
    source_environment: Path,
    runtime: Mapping[str, object],
) -> list[str]:
    """Return relocation problems found in a copied conda runtime."""

    problems: list[str] = []
    destination = canonical_path(destination_environment)
    executable = canonical_path(str(runtime.get("executable", "")))
    prefix = canonical_path(str(runtime.get("prefix", "")))
    purelib = canonical_path(str(runtime.get("purelib", "")))
    if not path_is_within(executable, destination):
        problems.append(f"sys.executable is outside the user environment: {executable}")
    if prefix != destination:
        problems.append(f"sys.prefix is {prefix}, expected {destination}")
    if not path_is_within(purelib, destination):
        problems.append(f"site-packages resolves outside the user environment: {purelib}")

    source = canonical_path(source_environment)
    leaked_paths = []
    for item in runtime.get("sys_path", []) or []:
        item_text = str(item)
        if item_text and path_is_within(item_text, source):
            leaked_paths.append(item_text)
    if leaked_paths:
        problems.append(
            "sys.path still contains the ArcGIS Pro template environment: "
            + ", ".join(leaked_paths)
        )
    return problems


def run_verifier(
    python_executable: Path,
    verifier_path: Path,
    logger: logging.Logger,
    only: Optional[Iterable[str]] = None,
) -> dict:
    command = [str(python_executable), "-I", str(verifier_path), "--json"]
    selected = list(only or ())
    if selected:
        command.extend(("--only", ",".join(selected)))
    try:
        completed = run_logged_command(command, logger, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DeploymentError(f"Environment verification could not run: {exc}") from exc
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise DeploymentError(
            "Environment verification returned an unreadable result."
        ) from exc


def failed_check_keys(report: Mapping[str, object]) -> list[str]:
    return [
        str(item["key"])
        for item in report.get("checks", [])
        if not item.get("ok")
    ]


def build_pip_install_command(
    python_executable: Path,
    package_names: Sequence[str],
    wheelhouse: Optional[Path] = None,
    *,
    constraints_path: Optional[Path] = None,
    force_reinstall: bool = False,
) -> list[str]:
    """Build a safe explicit-interpreter pip install command.

    Native dependencies remain wheel-only. The pywebview group makes one
    narrow exception for source-only ``proxy_tools``, which is pure Python.
    """

    command = [
        str(python_executable),
        "-I",
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        "--upgrade-strategy",
        "only-if-needed",
        "--only-binary",
        ":all:",
    ]
    package_keys = {requirement_name(item) for item in package_names}
    if "pywebview" in package_keys:
        for package in PYWEBVIEW_SOURCE_PACKAGES:
            command.extend(("--no-binary", package))
    if wheelhouse is not None:
        command.extend(("--no-index", "--find-links", str(wheelhouse)))
    if constraints_path is not None:
        command.extend(("--constraint", str(constraints_path)))
    if force_reinstall:
        # Repair only the requested top-level distribution. Reinstalling its
        # dependency graph needlessly replaces compatible Esri packages.
        command.extend(("--force-reinstall", "--no-deps"))
    command.extend(package_names)
    return command


def failed_distribution_is_installed(
    key: str, report: Mapping[str, object]
) -> bool:
    """Return whether a failed import still has installed distribution metadata."""

    return any(
        item.get("key") == key and not item.get("ok") and item.get("version")
        for item in report.get("checks", [])
    )


def package_version_snapshot(
    python_executable: Path,
    logger: logging.Logger,
    distributions: Sequence[str] = PACKAGE_SNAPSHOT_DISTRIBUTIONS,
) -> dict[str, Optional[str]]:
    """Return and log installed versions relevant to managed add-ons."""

    code = """
import importlib.metadata
import json
import sys

versions = {}
for distribution in sys.argv[1:]:
    try:
        versions[distribution] = importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        versions[distribution] = None
print(json.dumps(versions, sort_keys=True))
"""
    completed = run_logged_command(
        [str(python_executable), "-I", "-c", code, *distributions],
        logger,
        timeout=60,
    )
    if completed.returncode != 0:
        raise DeploymentError("Could not inspect managed package versions.")
    try:
        return json.loads(completed.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise DeploymentError("Managed package versions were unreadable.") from exc


def run_pip_check(
    python_executable: Path, logger: logging.Logger
) -> subprocess.CompletedProcess[str]:
    """Run pip's installed-dependency consistency check and log its result."""

    return run_logged_command(
        [
            str(python_executable),
            "-I",
            "-m",
            "pip",
            "check",
            "--disable-pip-version-check",
        ],
        logger,
        timeout=300,
    )


def pip_check_diagnostic(result: subprocess.CompletedProcess[str]) -> str:
    """Normalize pip-check output for comparison and user-facing errors."""

    output = "\n".join(
        line.strip()
        for line in (result.stdout + "\n" + result.stderr).splitlines()
        if line.strip()
    )
    return output or f"pip check exited with code {result.returncode} without details."


def evaluate_pip_check(
    before: subprocess.CompletedProcess[str],
    after: subprocess.CompletedProcess[str],
    logger: logging.Logger,
) -> None:
    """Reject dependency conflicts introduced by managed package installation."""

    if after.returncode == 0:
        logger.info("pip check succeeded after managed add-on installation.")
        return
    after_detail = pip_check_diagnostic(after)
    if before.returncode != 0 and pip_check_diagnostic(before) == after_detail:
        logger.warning(
            "pip check reports an unchanged pre-existing Esri environment issue:\n%s",
            after_detail,
        )
        print(
            "Warning: pip check found a pre-existing dependency issue; see the diagnostic log."
        )
        return
    raise DeploymentError(
        "Managed add-on installation introduced or changed a dependency conflict. "
        f"pip check reported: {after_detail}"
    )


def wheelhouse_for_python(project_root: Path, python_version: str) -> Optional[Path]:
    """Return a future offline wheelhouse only when explicitly marked complete."""

    parts = python_version.split(".")
    if len(parts) < 2:
        return None
    wheelhouse = project_root / "deployment" / "wheels" / f"py{parts[0]}{parts[1]}"
    if (wheelhouse / "WHEELHOUSE_READY").is_file():
        return wheelhouse
    return None


def install_missing_addons(
    python_executable: Path,
    verifier_path: Path,
    project_root: Path,
    logger: logging.Logger,
    *,
    dry_run: bool = False,
    reconcile_manifest: bool = False,
    initial_report: Optional[dict] = None,
) -> dict:
    """Apply managed requirements as needed and verify their imports."""

    report = initial_report or run_verifier(
        python_executable, verifier_path, logger, only=MANAGED_ADDONS.keys()
    )
    failed_keys = [key for key in MANAGED_ADDONS if key in failed_check_keys(report)]
    selected_keys = list(MANAGED_ADDONS) if reconcile_manifest else failed_keys
    if not selected_keys:
        logger.info("All SimpleGeorefGUI ArcGIS Pro add-ons are already installed.")
        return report

    requirements_path = project_root / "requirements-arcgis-pro.txt"
    constraints_path = project_root / "deployment" / CONSTRAINTS_FILENAME
    requirement_specs = managed_requirement_specs(requirements_path)
    managed_constraint_specs(constraints_path)
    packages = [requirement_specs[key] for key in selected_keys]
    runtime = inspect_python_runtime(python_executable, logger)
    wheelhouse = wheelhouse_for_python(project_root, str(runtime["version"]))
    if dry_run:
        logger.info("Dry run; would install missing packages: %s", ", ".join(packages))
        print("Would install missing packages: " + ", ".join(packages))
        command = build_pip_install_command(
            python_executable,
            packages,
            wheelhouse,
            constraints_path=constraints_path,
        )
        print("Command: " + subprocess.list2cmdline(command))
        return report


    logger.info("Managed package versions before installation:")
    package_version_snapshot(python_executable, logger)
    pip_check_before = run_pip_check(python_executable, logger)

    required_packages = [
        requirement_specs[key] for key in selected_keys if key in REQUIRED_MANAGED_ADDONS
    ]
    optional_packages = [
        requirement_specs[key] for key in selected_keys if key not in REQUIRED_MANAGED_ADDONS
    ]

    def attempt_install(package_group: Sequence[str], required: bool) -> bool:
        if not package_group:
            return True
        group_keys = {
            key
            for key, specification in requirement_specs.items()
            if specification in package_group
        }
        reinstall_top_level = any(
            key in failed_keys and failed_distribution_is_installed(key, report)
            for key in group_keys
        )
        command = build_pip_install_command(
            python_executable,
            package_group,
            wheelhouse,
            constraints_path=constraints_path,
            force_reinstall=reinstall_top_level,
        )
        try:
            completed = run_logged_command(command, logger, timeout=1800)
        except (OSError, subprocess.TimeoutExpired) as exc:
            if required:
                raise DeploymentError(
                    "Required package installation failed: "
                    + ", ".join(package_group)
                    + f". {exc}"
                ) from exc
            logger.warning(
                "Optional package installation failed for %s: %s",
                ", ".join(package_group),
                exc,
            )
            return False
        if completed.returncode == 0:
            return True
        if required:
            raise DeploymentError(
                "Required package installation failed: " + ", ".join(package_group)
            )
        logger.warning(
            "Optional package installation returned code %s for %s",
            completed.returncode,
            ", ".join(package_group),
        )
        return False

    print("Installing the few SimpleGeorefGUI packages not supplied by ArcGIS Pro...")
    attempt_install(required_packages, required=True)
    for package in optional_packages:
        if not attempt_install([package], required=False):
            print(
                f"Optional feature package {package} is unavailable; core launch can continue."
            )

    logger.info("Managed package versions after installation:")
    package_version_snapshot(python_executable, logger)
    pip_check_after = run_pip_check(python_executable, logger)
    evaluate_pip_check(pip_check_before, pip_check_after, logger)

    verified = run_verifier(
        python_executable, verifier_path, logger, only=MANAGED_ADDONS.keys()
    )
    remaining_required = [
        key
        for key in REQUIRED_MANAGED_ADDONS
        if key in failed_check_keys(verified)
    ]
    if remaining_required:
        raise DeploymentError(
            "Required installed package imports still failed: "
            + ", ".join(MANAGED_ADDONS[key] for key in remaining_required)
        )
    remaining_optional = [
        key
        for key in MANAGED_ADDONS
        if key not in REQUIRED_MANAGED_ADDONS and key in failed_check_keys(verified)
    ]
    if remaining_optional:
        logger.warning(
            "Optional feature packages remain unavailable: %s",
            ", ".join(MANAGED_ADDONS[key] for key in remaining_optional),
        )
    return verified


def metadata_path(environment: Path) -> Path:
    return environment / METADATA_FILENAME


def load_metadata(environment: Path) -> Optional[dict]:
    """Load deployment metadata, returning None for absent or malformed data."""

    try:
        value = json.loads(metadata_path(environment).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def write_metadata(environment: Path, metadata: Mapping[str, object]) -> None:
    """Atomically write deployment metadata inside the user environment."""

    target = metadata_path(environment)
    temporary = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.replace(temporary, target)


def current_signature(
    installation: ArcGISInstallation,
    source_runtime: Mapping[str, object],
    source_fingerprint: str,
    requirements_hash: str,
) -> dict:
    return {
        "arcgis_pro_version": installation.version,
        "arcgis_pro_build": installation.build,
        "arcgis_pro_install_dir": str(installation.install_dir),
        "source_environment": str(installation.source_environment),
        "python_version": str(source_runtime["version"]),
        "source_fingerprint": source_fingerprint,
        "requirements_sha256": requirements_hash,
    }


def stale_environment_reasons(
    metadata: Optional[Mapping[str, object]], signature: Mapping[str, object]
) -> list[str]:
    """Explain why an existing per-user environment must be rebuilt."""

    if metadata is None:
        return ["deployment metadata is missing or unreadable"]
    reasons: list[str] = []
    if metadata.get("schema_version") != METADATA_SCHEMA_VERSION:
        reasons.append("deployment metadata schema changed")
    for key, label in (
        ("arcgis_pro_version", "ArcGIS Pro version changed"),
        ("arcgis_pro_build", "ArcGIS Pro build changed"),
        ("python_version", "Python version changed"),
        ("source_fingerprint", "ArcGIS Pro Python package state changed"),
        ("requirements_sha256", "ArcGIS deployment requirements changed"),
    ):
        if metadata.get(key) != signature.get(key):
            reasons.append(label)
    for key, label in (
        ("arcgis_pro_install_dir", "ArcGIS Pro installation path changed"),
        ("source_environment", "ArcGIS Pro Python template path changed"),
    ):
        old_value = metadata.get(key)
        new_value = signature.get(key)
        if not old_value or not new_value or canonical_path(str(old_value)) != canonical_path(str(new_value)):
            reasons.append(label)
    return reasons


def should_use_fast_launch_path(
    *, force_rebuild: bool, stale_reasons: Sequence[str]
) -> bool:
    """Return whether metadata permits lightweight routine-launch checks."""

    return not force_rebuild and not stale_reasons


def create_metadata(
    paths: DeploymentPaths,
    installation: ArcGISInstallation,
    source_runtime: Mapping[str, object],
    source_fingerprint: str,
    requirements_hash: str,
    verification: Mapping[str, object],
) -> dict:
    """Create the persisted compatibility record for a verified environment."""

    signature = current_signature(
        installation, source_runtime, source_fingerprint, requirements_hash
    )
    return {
        "schema_version": METADATA_SCHEMA_VERSION,
        "deployment_version": DEPLOYMENT_VERSION,
        "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "windows_user": getpass.getuser(),
        "destination_environment": str(paths.destination_environment),
        "requirements_sha256": requirements_hash,
        "verification": {
            str(item["key"]): {
                "ok": bool(item["ok"]),
                "version": item.get("version"),
            }
            for item in verification.get("checks", [])
        },
        **signature,
    }


def test_write_access(directory: Path) -> tuple[bool, Optional[str]]:
    """Create and remove a small probe file under the requested directory."""

    try:
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix="simple-georef-write-test-", dir=directory, delete=False
        ) as probe:
            probe.write(b"write test")
            probe_path = Path(probe.name)
        probe_path.unlink()
        return True, None
    except OSError as exc:
        return False, str(exc)


def estimate_directory_size(directory: Path) -> int:
    total = 0
    for root, _directories, files in os.walk(directory):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
    return total


def _remove_readonly(function, path, _exc_info) -> None:
    try:
        os.chmod(path, 0o700)
        function(path)
    except OSError:
        raise


def assert_managed_environment_path(path: Path, environments_root: Path) -> None:
    """Refuse deletion outside the dedicated per-user conda environments root."""

    if canonical_path(path.parent) != canonical_path(environments_root):
        raise DeploymentError(f"Refusing to modify unexpected path: {path}")
    allowed = path.name.startswith(ENVIRONMENT_PREFIX) or path.name.startswith(
        f".{ENVIRONMENT_PREFIX}"
    )
    if not allowed:
        raise DeploymentError(f"Refusing to modify unexpected environment name: {path}")


def remove_managed_environment(path: Path, environments_root: Path) -> None:
    assert_managed_environment_path(path, environments_root)
    if path.exists():
        shutil.rmtree(path, onerror=_remove_readonly)


class EnvironmentLock:
    """A Windows byte-range lock held through setup and application execution."""

    def __init__(self, lock_path: Path):
        self.lock_path = lock_path
        self._handle = None

    def __enter__(self):
        if os.name != "nt":
            raise DeploymentError("The ArcGIS Pro deployment launcher requires Windows.")
        import msvcrt

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.lock_path.open("a+b")
        self._handle.seek(0, os.SEEK_END)
        if self._handle.tell() == 0:
            self._handle.write(b"0")
            self._handle.flush()
        self._handle.seek(0)
        try:
            msvcrt.locking(self._handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            self._handle.close()
            self._handle = None
            raise EnvironmentBusyError(
                "SimpleGeorefGUI is already running or its environment is being prepared. "
                "Close the application before repairing it."
            ) from exc
        self._handle.seek(0)
        self._handle.truncate()
        self._handle.write(
            json.dumps(
                {
                    "pid": os.getpid(),
                    "user": getpass.getuser(),
                    "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                }
            ).encode("utf-8")
        )
        self._handle.flush()
        return self

    def __exit__(self, _exc_type, _exc_value, _traceback):
        import msvcrt

        if self._handle is not None:
            try:
                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            finally:
                self._handle.close()
                self._handle = None


def recover_interrupted_replacement(
    paths: DeploymentPaths, logger: logging.Logger, *, dry_run: bool
) -> None:
    """Restore a saved environment if a prior replacement was interrupted."""

    destination = paths.destination_environment
    previous = paths.previous_environment
    if not previous.exists():
        return
    if dry_run:
        logger.info("Dry run; found recovery environment at %s", previous)
        print(f"Would recover or clean up interrupted replacement: {previous}")
        return

    if destination.exists() and metadata_path(destination).is_file():
        logger.warning("Removing leftover previous environment after completed replacement.")
        remove_managed_environment(previous, paths.environments_root)
        print("Removed an obsolete backup of this user's environment.")
        return

    if destination.exists():
        logger.warning("Removing incomplete destination before restoring previous environment.")
        remove_managed_environment(destination, paths.environments_root)
    os.replace(previous, destination)
    logger.info("Restored the previous environment after an interrupted replacement.")


def copy_environment(
    source: Path, destination: Path, logger: logging.Logger, *, dry_run: bool
) -> None:
    command = build_robocopy_command(source, destination)
    if dry_run:
        logger.info("Dry run; copy command: %s", subprocess.list2cmdline(command))
        print("Would copy the ArcGIS Pro Python template with:")
        print(subprocess.list2cmdline(command))
        return
    try:
        completed = run_logged_command(command, logger, timeout=7200)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DeploymentError(f"The ArcGIS Pro Python environment could not be copied: {exc}") from exc
    # Robocopy uses 0-7 for success/extra-file conditions and 8+ for failures.
    if completed.returncode >= 8:
        raise DeploymentError(
            f"The ArcGIS Pro Python environment copy failed (robocopy code {completed.returncode})."
        )


def validate_environment_report(report: Mapping[str, object]) -> list[str]:
    """Return failed checks that this ArcGIS-backed deployment promises."""

    required_keys = set(REQUIRED_MANAGED_ADDONS) | BASELINE_REQUIRED_CHECKS
    return [key for key in failed_check_keys(report) if key in required_keys]


def rebuild_environment(
    paths: DeploymentPaths,
    installation: ArcGISInstallation,
    source_runtime: Mapping[str, object],
    source_fingerprint: str,
    requirements_hash: str,
    project_root: Path,
    verifier_path: Path,
    logger: logging.Logger,
    *,
    dry_run: bool,
) -> Optional[dict]:
    """Replace the managed environment, rolling back if any check fails."""

    destination = paths.destination_environment
    previous = paths.previous_environment
    if dry_run:
        if destination.exists():
            print(f"Would preserve the current user environment at: {previous}")
        copy_environment(
            installation.source_environment, destination, logger, dry_run=True
        )
        missing = [MANAGED_ADDONS[key] for key in MANAGED_ADDONS]
        print("Would reconcile add-ons with requirements-arcgis-pro.txt: " + ", ".join(missing))
        return None

    source_size = estimate_directory_size(installation.source_environment)
    free_space = shutil.disk_usage(paths.environments_root).free
    required_space = int(source_size * 1.10)
    logger.info(
        "Source size estimate: %s bytes; free space: %s bytes; target reserve: %s bytes",
        source_size,
        free_space,
        required_space,
    )
    if free_space < required_space:
        raise DeploymentError(
            "There is not enough free space under LocalAppData to copy the ArcGIS Pro "
            f"Python environment. Approximately {required_space / (1024 ** 3):.1f} GB is needed."
        )

    assert_managed_environment_path(destination, paths.environments_root)
    assert_managed_environment_path(previous, paths.environments_root)
    moved_previous = False
    if previous.exists():
        remove_managed_environment(previous, paths.environments_root)
    if destination.exists():
        os.replace(destination, previous)
        moved_previous = True
        logger.info("Preserved previous environment at %s", previous)

    try:
        copy_environment(
            installation.source_environment, destination, logger, dry_run=False
        )
        (destination / BUILD_MARKER_FILENAME).write_text(
            dt.datetime.now(dt.timezone.utc).isoformat(), encoding="utf-8"
        )
        runtime = inspect_python_runtime(destination / "python.exe", logger)
        relocation_problems = validate_copied_runtime(
            destination, installation.source_environment, runtime
        )
        if relocation_problems:
            raise DeploymentError(
                "The copied ArcGIS Pro Python environment is not safely relocatable: "
                + "; ".join(relocation_problems)
            )

        baseline = run_verifier(
            destination / "python.exe",
            verifier_path,
            logger,
            only=BASELINE_COPY_CHECKS,
        )
        baseline_failures = [
            key for key in failed_check_keys(baseline) if key in BASELINE_REQUIRED_CHECKS
        ]
        if baseline_failures:
            raise DeploymentError(
                "The copied ArcGIS Pro environment failed its baseline import checks: "
                + ", ".join(baseline_failures)
            )

        install_missing_addons(
            destination / "python.exe",
            verifier_path,
            project_root,
            logger,
            reconcile_manifest=True,
        )
        final_report = run_verifier(
            destination / "python.exe", verifier_path, logger
        )
        promised_failures = validate_environment_report(final_report)
        if promised_failures:
            raise DeploymentError(
                "The prepared environment failed verification: "
                + ", ".join(promised_failures)
            )
        metadata = create_metadata(
            paths,
            installation,
            source_runtime,
            source_fingerprint,
            requirements_hash,
            final_report,
        )
        write_metadata(destination, metadata)
        (destination / BUILD_MARKER_FILENAME).unlink(missing_ok=True)
    except BaseException:
        logger.exception("Environment replacement failed; starting rollback.")
        if destination.exists():
            remove_managed_environment(destination, paths.environments_root)
        if moved_previous and previous.exists():
            os.replace(previous, destination)
            logger.info("Restored the previous user environment.")
        raise

    if moved_previous and previous.exists():
        remove_managed_environment(previous, paths.environments_root)
        print("Replaced and removed this user's previous SimpleGeorefGUI environment.")
    return final_report


def log_diagnostics(
    logger: logging.Logger,
    installation: ArcGISInstallation,
    paths: DeploymentPaths,
    source_runtime: Mapping[str, object],
) -> None:
    logger.info("Deployment version: %s", DEPLOYMENT_VERSION)
    logger.info("Windows user: %s", getpass.getuser())
    logger.info("Machine name: %s", platform.node())
    logger.info("ArcGIS Pro install: %s", installation.install_dir)
    logger.info("ArcGIS Pro version: %s", installation.version)
    logger.info("ArcGIS Pro build: %s", installation.build or "unknown")
    logger.info("ArcGIS registry source: %s", installation.registry_source or "path scan")
    logger.info("Source environment: %s", installation.source_environment)
    logger.info("Source Python: %s", installation.source_python)
    logger.info("Source Python version: %s", source_runtime.get("version"))
    logger.info("Destination environment: %s", paths.destination_environment)


def print_check_report(report: Mapping[str, object]) -> None:
    """Print the verifier's concise layout without importing it as a module."""

    print("\nSimpleGeorefGUI environment check\n")
    arcgis = [
        item for item in report.get("checks", []) if item.get("category") == "arcgis_pro"
    ]
    if arcgis:
        status = "OK" if all(item.get("ok") for item in arcgis) else "LIMITED"
        print(f"{'ArcGIS Pro:':20} {status}")
    for item in report.get("checks", []):
        if item.get("ok"):
            detail = "OK"
            if item.get("version"):
                detail += f" ({item['version']})"
        else:
            detail = "MISSING: " + str(item.get("error") or "import failed")
        print(f"{str(item['label']) + ':':20} {detail}")
    print()
    if report.get("launch_ready") and not failed_check_keys(report):
        print("Environment ready.")
    elif report.get("launch_ready"):
        print("Environment can launch, but one or more optional ArcGIS features are unavailable.")
    else:
        print("Environment is not ready to launch SimpleGeorefGUI.")


def launch_application(
    python_executable: Path,
    application_path: Path,
    project_root: Path,
    logger: logging.Logger,
) -> int:
    """Launch the GUI with an explicit interpreter and wait while holding the lock."""

    command = [str(python_executable), "-E", "-s", str(application_path)]
    logger.info("Launch command: %s", subprocess.list2cmdline(command))
    print("Opening SimpleGeorefGUI...")
    try:
        process = subprocess.Popen(
            command,
            cwd=project_root,
            env=clean_subprocess_environment(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
    except OSError as exc:
        raise ApplicationLaunchError(
            f"SimpleGeorefGUI could not be started: {exc}"
        ) from exc
    if process.stdout is not None:
        for line in process.stdout:
            if line.strip():
                logger.info("application: %s", line.rstrip())
    return_code = process.wait()
    logger.info("Application exit code: %s", return_code)
    if return_code != 0:
        raise ApplicationLaunchError(
            f"SimpleGeorefGUI exited unexpectedly (code {return_code})."
        )
    return return_code


def run_map_picker_diagnostic(
    python_executable: Path,
    diagnostic_path: Path,
    logger: logging.Logger,
) -> int:
    """Run the interactive EdgeChromium smoke test in the managed runtime."""

    try:
        completed = run_logged_command(
            [str(python_executable), "-I", str(diagnostic_path), "--smoke-test"],
            logger,
            timeout=900,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DeploymentError(f"Map Picker diagnosis could not run: {exc}") from exc
    if completed.stdout.strip():
        print(completed.stdout.rstrip())
    if completed.returncode != 0:
        detail = completed.stderr.strip() or "See the diagnostic log for the traceback."
        raise DeploymentError(
            "The pywebview EdgeChromium smoke test failed. " + redact_text(detail)
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare and launch SimpleGeorefGUI for the current Windows user."
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--repair",
        action="store_true",
        help="rebuild this user's environment, verify it, and exit",
    )
    modes.add_argument(
        "--reset-environment",
        action="store_true",
        help="alias for --repair",
    )
    modes.add_argument(
        "--diagnose",
        action="store_true",
        help="inspect ArcGIS Pro and deployment readiness without changing the environment",
    )
    modes.add_argument(
        "--diagnose-map-picker",
        action="store_true",
        help="open a minimal EdgeChromium window and report Map Picker runtime details",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show setup/repair actions without copying, installing, deleting, or launching",
    )
    parser.add_argument(
        "--no-launch",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser


def run(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if os.name != "nt":
        raise DeploymentError("The ArcGIS Pro deployment launcher requires Windows.")
    local_app_data_value = os.environ.get("LOCALAPPDATA")
    if not local_app_data_value:
        raise DeploymentError("Windows did not provide a LocalAppData location for this user.")
    local_app_data = Path(local_app_data_value)
    mode = (
        "diagnose-map-picker"
        if args.diagnose_map_picker
        else "diagnose" if args.diagnose else "setup"
    )
    logger, log_path = configure_logging(local_app_data, mode)
    run.log_path = log_path
    logger.info("Starting %s", mode)

    project_root = Path(__file__).resolve().parent.parent
    verifier_path = project_root / "deployment" / "verify_environment.py"
    requirements_path = project_root / "requirements-arcgis-pro.txt"
    constraints_path = project_root / "deployment" / CONSTRAINTS_FILENAME
    application_path = project_root / "simple_georef_gui.py"
    map_picker_diagnostic_path = project_root / "deployment" / "diagnose_map_picker.py"
    for required_path in (
        verifier_path,
        requirements_path,
        constraints_path,
        application_path,
        map_picker_diagnostic_path,
    ):
        if not required_path.is_file():
            raise DeploymentError(f"Required project file is missing: {required_path}")

    installation = discover_arcgis_pro()
    paths = build_deployment_paths(local_app_data, installation.version)
    source_runtime = inspect_python_runtime(installation.source_python, logger)
    if not python_version_supported(str(source_runtime.get("version", ""))):
        raise DeploymentError(
            "This ArcGIS Pro release uses Python "
            f"{source_runtime.get('version', 'unknown')}, but SimpleGeorefGUI requires "
            "Python 3.10 or newer. Upgrade ArcGIS Pro before using this launcher."
        )
    source_fingerprint = source_environment_fingerprint(
        installation.source_environment
    )
    requirements_hash = requirements_fingerprint(requirements_path, constraints_path)
    log_diagnostics(logger, installation, paths, source_runtime)

    source_runtime_problems = validate_copied_runtime(
        installation.source_environment,
        installation.source_environment,
        source_runtime,
    )
    # The source is expected to point at itself; only prefix/executable/purelib checks apply.
    source_runtime_problems = [
        problem for problem in source_runtime_problems if "sys.path still contains" not in problem
    ]
    if source_runtime_problems:
        raise DeploymentError(
            "ArcGIS Pro's Python template failed its runtime check: "
            + "; ".join(source_runtime_problems)
        )

    print(f"ArcGIS Pro {installation.version}: {installation.install_dir}")
    print(f"Per-user environment: {paths.destination_environment}")
    print(f"Diagnostic log: {log_path}")

    write_ok, write_error = test_write_access(paths.environments_root)
    logger.info("Destination write-access test: %s (%s)", write_ok, write_error or "OK")
    if not write_ok:
        raise DeploymentError(
            "Windows policy does not allow this user to write the required LocalAppData "
            f"location: {paths.environments_root}. {write_error}"
        )

    if args.diagnose_map_picker:
        if not paths.destination_environment.exists():
            raise DeploymentError(
                "The per-user environment does not exist. Run SimpleGeorefGUI once, "
                "then retry --diagnose-map-picker."
            )
        metadata = load_metadata(paths.destination_environment)
        signature = current_signature(
            installation, source_runtime, source_fingerprint, requirements_hash
        )
        stale_reasons = stale_environment_reasons(metadata, signature)
        if stale_reasons:
            raise DeploymentError(
                "The per-user environment needs repair before Map Picker diagnosis: "
                + "; ".join(stale_reasons)
            )
        runtime = inspect_python_runtime(
            paths.destination_environment / "python.exe", logger
        )
        relocation_problems = validate_copied_runtime(
            paths.destination_environment,
            installation.source_environment,
            runtime,
        )
        if relocation_problems:
            raise DeploymentError(
                "The copied runtime is incompatible: " + "; ".join(relocation_problems)
            )
        with EnvironmentLock(paths.lock_file):
            return run_map_picker_diagnostic(
                paths.destination_environment / "python.exe",
                map_picker_diagnostic_path,
                logger,
            )

    if args.diagnose:
        metadata = load_metadata(paths.destination_environment)
        signature = current_signature(
            installation, source_runtime, source_fingerprint, requirements_hash
        )
        reasons = stale_environment_reasons(metadata, signature) if paths.destination_environment.exists() else []
        source_baseline = run_verifier(
            installation.source_python,
            verifier_path,
            logger,
            only=BASELINE_COPY_CHECKS,
        )
        source_addons = run_verifier(
            installation.source_python,
            verifier_path,
            logger,
            only=MANAGED_ADDONS.keys(),
        )
        print("\nDeployment diagnosis")
        print(f"Source Python: {installation.source_python}")
        print(f"Python version: {source_runtime['version']}")
        print("LocalAppData write access: OK")
        baseline_failures = failed_check_keys(source_baseline)
        if baseline_failures:
            print("ArcGIS Pro template imports: FAILED (" + ", ".join(baseline_failures) + ")")
        else:
            print("ArcGIS Pro template imports: OK")
        missing_source_addons = [
            MANAGED_ADDONS[key]
            for key in MANAGED_ADDONS
            if key in failed_check_keys(source_addons)
        ]
        if missing_source_addons:
            print("Add-ons that setup would install: " + ", ".join(missing_source_addons))
        else:
            print("Additional SimpleGeorefGUI packages: already available")
        if not paths.destination_environment.exists():
            print("Per-user environment: not created yet")
        elif reasons:
            print("Per-user environment: rebuild needed")
            for reason in reasons:
                print(f"  - {reason}")
        else:
            print("Per-user environment metadata: current")
            runtime = inspect_python_runtime(paths.destination_environment / "python.exe", logger)
            problems = validate_copied_runtime(
                paths.destination_environment, installation.source_environment, runtime
            )
            if problems:
                print("Copied runtime: incompatible")
                for problem in problems:
                    print(f"  - {problem}")
            else:
                report = run_verifier(
                    paths.destination_environment / "python.exe",
                    verifier_path,
                    logger,
                    only=FAST_LAUNCH_CHECKS,
                )
                print_check_report(report)
        return 0

    if args.dry_run:
        metadata = load_metadata(paths.destination_environment)
        signature = current_signature(
            installation, source_runtime, source_fingerprint, requirements_hash
        )
        reasons = stale_environment_reasons(metadata, signature) if paths.destination_environment.exists() else ["environment does not exist"]
        print("\nDry run: no environment, package, deletion, or launch changes will occur.")
        if args.repair or args.reset_environment:
            print("Repair was requested; the environment would be rebuilt.")
        elif reasons:
            print("The environment would be built/rebuilt because:")
            for reason in reasons:
                print(f"  - {reason}")
        else:
            print("The existing environment metadata is current; it would be verified.")
        if args.repair or args.reset_environment or reasons:
            rebuild_environment(
                paths,
                installation,
                source_runtime,
                source_fingerprint,
                requirements_hash,
                project_root,
                verifier_path,
                logger,
                dry_run=True,
            )
        else:
            runtime = inspect_python_runtime(
                paths.destination_environment / "python.exe", logger
            )
            problems = validate_copied_runtime(
                paths.destination_environment, installation.source_environment, runtime
            )
            if problems:
                print("The runtime check would trigger a rebuild:")
                for problem in problems:
                    print(f"  - {problem}")
            else:
                report = run_verifier(
                    paths.destination_environment / "python.exe", verifier_path, logger
                )
                missing_addons = [
                    MANAGED_ADDONS[key]
                    for key in MANAGED_ADDONS
                    if key in failed_check_keys(report)
                ]
                if missing_addons:
                    print("Would install missing packages: " + ", ".join(missing_addons))
                else:
                    print("All deployment dependencies are currently available.")
        return 0

    with EnvironmentLock(paths.lock_file):
        recover_interrupted_replacement(paths, logger, dry_run=False)
        force_rebuild = args.repair or args.reset_environment
        metadata = load_metadata(paths.destination_environment)
        signature = current_signature(
            installation, source_runtime, source_fingerprint, requirements_hash
        )
        stale_reasons = (
            stale_environment_reasons(metadata, signature)
            if paths.destination_environment.exists()
            else ["environment does not exist"]
        )
        needs_rebuild = not should_use_fast_launch_path(
            force_rebuild=force_rebuild, stale_reasons=stale_reasons
        )
        final_report: Optional[dict] = None

        if needs_rebuild:
            if force_rebuild:
                print("Repairing this user's SimpleGeorefGUI environment...")
            elif paths.destination_environment.exists():
                print("ArcGIS Pro or the deployment changed; refreshing this user's environment...")
                logger.info("Stale environment reasons: %s", "; ".join(stale_reasons))
            else:
                print("Preparing SimpleGeorefGUI for this Windows user...")
                print("This is required only the first time you run the application.")
            final_report = rebuild_environment(
                paths,
                installation,
                source_runtime,
                source_fingerprint,
                requirements_hash,
                project_root,
                verifier_path,
                logger,
                dry_run=False,
            )
        else:
            try:
                runtime = inspect_python_runtime(
                    paths.destination_environment / "python.exe", logger
                )
                relocation_problems = validate_copied_runtime(
                    paths.destination_environment,
                    installation.source_environment,
                    runtime,
                )
                if relocation_problems:
                    raise DeploymentError("; ".join(relocation_problems))
                fast_report = run_verifier(
                    paths.destination_environment / "python.exe",
                    verifier_path,
                    logger,
                    only=FAST_LAUNCH_CHECKS,
                )
                required_baseline_failures = [
                    key
                    for key in failed_check_keys(fast_report)
                    if key in BASELINE_REQUIRED_CHECKS
                ]
                if required_baseline_failures:
                    raise DeploymentError(
                        "Baseline imports failed: "
                        + ", ".join(required_baseline_failures)
                    )
            except DeploymentError as exc:
                logger.warning("Existing environment validation failed: %s", exc)
                print("The existing user environment is incompatible; rebuilding it...")
                final_report = rebuild_environment(
                    paths,
                    installation,
                    source_runtime,
                    source_fingerprint,
                    requirements_hash,
                    project_root,
                    verifier_path,
                    logger,
                    dry_run=False,
                )
            else:
                failed_addons = [
                    key
                    for key in MANAGED_ADDONS
                    if key in failed_check_keys(fast_report)
                ]
                if failed_addons:
                    install_missing_addons(
                        paths.destination_environment / "python.exe",
                        verifier_path,
                        project_root,
                        logger,
                        initial_report=fast_report,
                    )
                    final_report = run_verifier(
                        paths.destination_environment / "python.exe",
                        verifier_path,
                        logger,
                        only=FAST_LAUNCH_CHECKS,
                    )
                else:
                    logger.info(
                        "Current-environment fast path passed; heavy ArcGIS imports skipped."
                    )
                    final_report = fast_report
                promised_failures = validate_environment_report(final_report)
                if promised_failures:
                    raise DeploymentError(
                        "The existing environment failed verification: "
                        + ", ".join(promised_failures)
                    )

        if final_report is None:
            raise DeploymentError("Environment setup completed without a verification result.")
        print_check_report(final_report)
        if args.repair or args.reset_environment or args.no_launch:
            print("Repair complete. SimpleGeorefGUI is ready for this Windows user.")
            return 0
        return launch_application(
            paths.destination_environment / "python.exe",
            application_path,
            project_root,
            logger,
        )


run.log_path = None


def main(argv: Optional[list[str]] = None) -> int:
    try:
        return run(argv)
    except ApplicationLaunchError as exc:
        print("\nSimpleGeorefGUI could not be opened.\n", file=sys.stderr)
        print("Problem:", file=sys.stderr)
        print(redact_text(exc), file=sys.stderr)
        log_path = run.log_path
        if log_path:
            print(f"\nDiagnostic log:\n{log_path}", file=sys.stderr)
            print("\nPlease provide this log when requesting assistance.", file=sys.stderr)
        return 4
    except EnvironmentBusyError as exc:
        print(f"\n{exc}", file=sys.stderr)
        log_path = run.log_path
        if log_path:
            print(f"\nDiagnostic log:\n{log_path}", file=sys.stderr)
        return 3
    except DeploymentError as exc:
        print("\nSimpleGeorefGUI setup could not be completed.\n", file=sys.stderr)
        print("Problem:", file=sys.stderr)
        print(redact_text(exc), file=sys.stderr)
        log_path = run.log_path
        if log_path:
            print(f"\nDiagnostic log:\n{log_path}", file=sys.stderr)
            print("\nPlease provide this log when requesting assistance.", file=sys.stderr)
        return 2
    except BaseException as exc:
        log_path = run.log_path
        logger = logging.getLogger(f"simple_georef_deployment.{os.getpid()}")
        if logger.handlers:
            logger.exception("Unexpected deployment failure")
        print("\nSimpleGeorefGUI setup encountered an unexpected problem.", file=sys.stderr)
        print(redact_text(f"{type(exc).__name__}: {exc}"), file=sys.stderr)
        if log_path:
            print(f"\nDiagnostic log:\n{log_path}", file=sys.stderr)
            print("\nPlease provide this log when requesting assistance.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
