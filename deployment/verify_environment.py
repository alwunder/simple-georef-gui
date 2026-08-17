"""Verify the Python dependencies used by SimpleGeorefGUI.

Each third-party import runs in a child interpreter so that a native-extension
failure cannot hide the status of every other dependency.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class DependencyCheck:
    """Describe one import and the feature group that uses it."""

    key: str
    label: str
    module: Optional[str]
    distribution: Optional[str]
    category: str
    required_for_launch: bool = False


CHECKS = (
    DependencyCheck("python", "Python", None, None, "runtime", True),
    DependencyCheck("tkinter", "Tkinter", "tkinter", None, "launch", True),
    DependencyCheck("numpy", "NumPy", "numpy", "numpy", "launch", True),
    DependencyCheck("pillow", "Pillow", "PIL.Image", "Pillow", "launch", True),
    DependencyCheck("pyproj", "pyproj", "pyproj", "pyproj", "launch", True),
    DependencyCheck("pymupdf", "PyMuPDF", "fitz", "PyMuPDF", "optional"),
    DependencyCheck("pywebview", "pywebview", "webview", "pywebview", "optional"),
    DependencyCheck("arcpy", "ArcPy", "arcpy", None, "arcgis_pro"),
    DependencyCheck("arcgis", "ArcGIS API", "arcgis", "arcgis", "arcgis_pro"),
    DependencyCheck("gdal", "GDAL", "osgeo.gdal", "GDAL", "arcgis_pro"),
)


def _check_import(check: DependencyCheck, timeout_seconds: int) -> dict:
    if check.module is None:
        return {
            **asdict(check),
            "ok": True,
            "version": platform.python_version(),
            "error": None,
        }

    child_code = """
import importlib
import importlib.metadata
import json
import sys

module_name, distribution_name = sys.argv[1], sys.argv[2]
try:
    importlib.import_module(module_name)
    version = None
    if distribution_name:
        try:
            version = importlib.metadata.version(distribution_name)
        except importlib.metadata.PackageNotFoundError:
            pass
    print(json.dumps({"ok": True, "version": version, "error": None}))
except BaseException as exc:
    print(json.dumps({
        "ok": False,
        "version": None,
        "error": f"{type(exc).__name__}: {exc}",
    }))
"""
    try:
        completed = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                child_code,
                check.module,
                check.distribution or "",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        result = {
            "ok": False,
            "version": None,
            "error": f"Import timed out after {timeout_seconds} seconds",
        }
    else:
        output_lines = [line for line in completed.stdout.splitlines() if line.strip()]
        try:
            result = json.loads(output_lines[-1])
        except (IndexError, json.JSONDecodeError):
            detail = completed.stderr.strip() or completed.stdout.strip()
            result = {
                "ok": False,
                "version": None,
                "error": detail or f"Import process exited with code {completed.returncode}",
            }

    return {**asdict(check), **result}


def run_checks(keys: Optional[Iterable[str]] = None, timeout_seconds: int = 120) -> dict:
    """Run selected dependency checks and return a serializable report."""

    selected = set(keys or ())
    checks = [check for check in CHECKS if not selected or check.key in selected]
    results = [_check_import(check, timeout_seconds) for check in checks]
    launch_ready = all(
        result["ok"] for result in results if result["required_for_launch"]
    )
    optional_missing = [
        result["key"]
        for result in results
        if not result["ok"] and not result["required_for_launch"]
    ]
    arcgis_results = [result for result in results if result["category"] == "arcgis_pro"]
    arcgis_ready = bool(arcgis_results) and all(result["ok"] for result in arcgis_results)
    return {
        "python_executable": sys.executable,
        "python_version": platform.python_version(),
        "launch_ready": launch_ready,
        "arcgis_features_ready": arcgis_ready,
        "optional_missing": optional_missing,
        "checks": results,
    }


def format_report(report: dict) -> str:
    """Format a concise, user-facing dependency report."""

    lines = ["SimpleGeorefGUI environment check", ""]
    arcgis_checks = [
        item for item in report["checks"] if item["category"] == "arcgis_pro"
    ]
    if arcgis_checks:
        arcgis_ok = all(item["ok"] for item in arcgis_checks)
        lines.append(f"{'ArcGIS Pro:':20} {'OK' if arcgis_ok else 'LIMITED'}")

    for result in report["checks"]:
        status = "OK"
        if not result["ok"]:
            suffix = "required" if result["required_for_launch"] else "optional feature"
            status = f"MISSING ({suffix}): {result['error']}"
        elif result.get("version"):
            status = f"OK ({result['version']})"
        lines.append(f"{result['label'] + ':':20} {status}")

    lines.append("")
    if report["launch_ready"]:
        if report["optional_missing"]:
            lines.append("Environment can launch; some optional features are unavailable.")
        else:
            lines.append("Environment ready.")
    else:
        lines.append("Environment is not ready to launch SimpleGeorefGUI.")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument(
        "--only",
        help="comma-separated check keys (for example: python,tkinter,pyproj)",
    )
    parser.add_argument("--timeout", type=int, default=120, help="per-import timeout")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    keys = [item.strip() for item in args.only.split(",")] if args.only else None
    known_keys = {check.key for check in CHECKS}
    if keys and any(key not in known_keys for key in keys):
        unknown = sorted(set(keys) - known_keys)
        raise SystemExit(f"Unknown check key(s): {', '.join(unknown)}")

    report = run_checks(keys=keys, timeout_seconds=max(1, args.timeout))
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(format_report(report))
    return 0 if report["launch_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
