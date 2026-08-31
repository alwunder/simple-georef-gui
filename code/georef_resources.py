"""Resolve immutable application resources relative to this package."""

from pathlib import Path


PACKAGE_DIRECTORY = Path(__file__).resolve().parent
ASSET_DIRECTORY = PACKAGE_DIRECTORY / "assets"


def package_resource_path(filename):
    """Return an immutable resource path for source or installed execution."""

    return PACKAGE_DIRECTORY / filename


def asset_path(filename):
    """Return an application asset path for source or installed execution."""

    return ASSET_DIRECTORY / filename
