"""Resolve immutable resources and per-user application data paths."""

import os
import sys
from pathlib import Path


PACKAGE_DIRECTORY = Path(__file__).resolve().parent
ASSET_DIRECTORY = PACKAGE_DIRECTORY / "assets"


def package_resource_path(filename):
    """Return an immutable resource path for source or installed execution."""

    return PACKAGE_DIRECTORY / filename


def asset_path(filename):
    """Return an application asset path for source or installed execution."""

    return ASSET_DIRECTORY / filename


def user_data_directory():
    """Return the writable, current-user directory for mutable app data."""

    override = os.environ.get("SIMPLE_GEOREF_GUI_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base_directory = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base_directory:
            return Path(base_directory) / "SimpleGeorefGUI"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "SimpleGeorefGUI"
    base_directory = os.environ.get(
        "XDG_DATA_HOME", Path.home() / ".local" / "share"
    )
    return Path(base_directory) / "simple-georef-gui"


def user_data_path(filename):
    """Return a path below the per-user data directory."""

    return user_data_directory() / filename
