"""Diagnose pywebview's Windows EdgeChromium backend without ArcGIS Online."""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import os
import platform
import sys
import threading
import traceback
from typing import Optional


WEBVIEW2_CLIENT_ID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
DIAGNOSTIC_DISTRIBUTIONS = (
    "pywebview",
    "pythonnet",
    "clr_loader",
    "proxy_tools",
    "bottle",
    "typing_extensions",
)


def distribution_versions() -> dict[str, Optional[str]]:
    """Return installed versions for the focused Map Picker dependency chain."""

    versions: dict[str, Optional[str]] = {}
    for distribution in DIAGNOSTIC_DISTRIBUTIONS:
        try:
            versions[distribution] = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            versions[distribution] = None
    return versions


def webview2_registry_records() -> list[dict[str, str]]:
    """Read Microsoft WebView2 Evergreen Runtime version registry records."""

    if os.name != "nt":
        return []
    import winreg

    records: list[dict[str, str]] = []
    keys = (
        rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT_ID}",
        rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT_ID}",
    )
    for hive, hive_name in (
        (winreg.HKEY_CURRENT_USER, "HKCU"),
        (winreg.HKEY_LOCAL_MACHINE, "HKLM"),
    ):
        for key_name in keys:
            try:
                with winreg.OpenKey(hive, key_name) as key:
                    version = str(winreg.QueryValueEx(key, "pv")[0])
            except OSError:
                continue
            records.append(
                {"registry_key": f"{hive_name}\\{key_name}", "version": version}
            )
    return records


def gather_diagnostic_metadata() -> dict:
    """Gather non-secret runtime and backend preflight information."""

    webview2_records = webview2_registry_records()
    metadata = {
        "python_executable": sys.executable,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "packages": distribution_versions(),
        "clr_loads": False,
        "clr_error": None,
        "edgechromium_imports": False,
        "edgechromium_error": None,
        "webview2_registry": webview2_records,
        "webview2_available": any(
            record.get("version") not in (None, "", "0.0.0.0")
            for record in webview2_records
        ),
    }
    try:
        importlib.import_module("clr")
        metadata["clr_loads"] = True
    except BaseException as exc:
        metadata["clr_error"] = f"{type(exc).__name__}: {exc}"
    try:
        importlib.import_module("webview.platforms.edgechromium")
        metadata["edgechromium_imports"] = True
    except BaseException as exc:
        metadata["edgechromium_error"] = f"{type(exc).__name__}: {exc}"
    return metadata


def format_metadata(metadata: dict) -> str:
    """Format focused Map Picker diagnostics for a console and setup log."""

    lines = [
        "SimpleGeorefGUI Map Picker diagnostic",
        "",
        f"Python executable: {metadata['python_executable']}",
        f"Python version: {metadata['python_version']}",
    ]
    for package, version in metadata["packages"].items():
        lines.append(f"{package}: {version or 'NOT INSTALLED'}")
    lines.extend(
        (
            f"clr import: {'OK' if metadata['clr_loads'] else 'FAILED'}",
            "EdgeChromium backend import: "
            + ("OK" if metadata["edgechromium_imports"] else "FAILED"),
        )
    )
    if metadata["clr_error"]:
        lines.append(f"clr error: {metadata['clr_error']}")
    if metadata["edgechromium_error"]:
        lines.append(f"EdgeChromium error: {metadata['edgechromium_error']}")
    records = metadata["webview2_registry"]
    if metadata["webview2_available"]:
        for record in records:
            lines.append(
                f"WebView2 Runtime: {record['version']} ({record['registry_key']})"
            )
    elif records:
        lines.append("WebView2 Runtime registry records exist but report no installed version.")
    else:
        lines.append("WebView2 Runtime registry record: NOT FOUND")
    return "\n".join(lines)


def run_smoke_test(*, auto_close: bool = False) -> bool:
    """Open a minimal EdgeChromium window and return whether its page loaded."""

    import webview

    loaded = threading.Event()
    html = """
<!doctype html>
<html><body style="font-family: Segoe UI, sans-serif; margin: 2rem">
<h2>SimpleGeorefGUI Map Picker test</h2>
<p>If you can see this window, the pywebview backend is working.</p>
<p>Close this window to finish the diagnostic.</p>
</body></html>
"""
    window = webview.create_window(
        "SimpleGeorefGUI Map Picker test", html=html, width=720, height=360
    )

    def on_loaded(*_args):
        loaded.set()
        if auto_close:
            threading.Timer(1.0, window.destroy).start()

    window.events.loaded += on_loaded
    webview.start(gui="edgechromium", debug=False)
    return loaded.is_set()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="open a minimal local EdgeChromium window that the user closes manually",
    )
    parser.add_argument("--json", action="store_true", help="emit metadata as JSON")
    parser.add_argument("--auto-close", action="store_true", help=argparse.SUPPRESS)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        metadata = gather_diagnostic_metadata()
        print(
            json.dumps(metadata, indent=2, sort_keys=True)
            if args.json
            else format_metadata(metadata)
        )
        if not metadata["clr_loads"] or not metadata["edgechromium_imports"]:
            return 1
        if args.smoke_test:
            print("\nOpening the minimal EdgeChromium smoke-test window...")
            loaded = run_smoke_test(auto_close=args.auto_close)
            print(
                "EdgeChromium smoke test: "
                + ("PASSED" if loaded else "FAILED (the page did not report loaded)")
            )
            return 0 if loaded else 1
        return 0
    except BaseException:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
