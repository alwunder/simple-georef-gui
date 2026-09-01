"""Controlled migration tests for per-user mutable application state."""

import json

import pytest

from code import georef_actions, georef_map_picker


@pytest.mark.parametrize(
    "source_filename",
    [
        georef_actions.PORTAL_SETTINGS_FILENAME,
        georef_actions.LEGACY_PORTAL_SETTINGS_FILENAME,
    ],
)
def test_portal_settings_migrate_from_package_or_legacy_source(
    monkeypatch,
    tmp_path,
    source_filename,
):
    """Copy packaged defaults or legacy settings into writable user storage."""

    package_directory = tmp_path / "package"
    user_directory = tmp_path / "user-data"
    package_directory.mkdir()
    source_path = package_directory / source_filename
    source_path.write_text(
        json.dumps({"portal_url": "https://example.invalid", "username": "test-user"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        georef_actions,
        "package_resource_path",
        lambda filename: package_directory / filename,
    )
    monkeypatch.setattr(
        georef_actions,
        "user_data_path",
        lambda filename: user_directory / filename,
    )

    dialog = object.__new__(georef_actions.ReferencePointDialog)
    settings = dialog._load_map_picker_settings()

    destination_path = user_directory / georef_actions.PORTAL_SETTINGS_FILENAME
    assert settings["portal_url"] == "https://example.invalid"
    assert settings["username"] == "test-user"
    assert json.loads(destination_path.read_text(encoding="utf-8"))["username"] == "test-user"
    assert source_path.is_file()


def test_map_picker_state_migrates_from_source_adjacent_file(monkeypatch, tmp_path):
    """Load legacy map state and persist it beneath the per-user directory."""

    destination_path = tmp_path / "user-data" / "georef_map_picker_state.json"
    legacy_path = tmp_path / "package" / "georef_map_picker_state.json"
    legacy_path.parent.mkdir()
    legacy_state = {"zoom": 7, "center": [-86.7, 36.1]}
    legacy_path.write_text(json.dumps(legacy_state), encoding="utf-8")
    monkeypatch.setattr(georef_map_picker, "_STATE_PATH", destination_path)
    monkeypatch.setattr(georef_map_picker, "_LEGACY_STATE_PATHS", (legacy_path,))

    assert georef_map_picker._load_state() == legacy_state
    assert json.loads(destination_path.read_text(encoding="utf-8")) == legacy_state
    assert legacy_path.is_file()


def _oauth_actions_with_paths(monkeypatch, tmp_path):
    actions = object.__new__(georef_actions.GeoRefActions)
    destination_path = tmp_path / "user-data" / georef_actions.ARCGIS_OAUTH_SESSION_FILENAME
    source_path = tmp_path / "package" / georef_actions.ARCGIS_OAUTH_SESSION_FILENAME
    other_legacy_path = tmp_path / "package" / georef_actions.LEGACY_ARCGIS_OAUTH_SESSION_FILENAME
    source_path.parent.mkdir()
    monkeypatch.setattr(actions, "_arcgis_oauth_cache_path", lambda: str(destination_path))
    monkeypatch.setattr(actions, "_source_arcgis_oauth_cache_path", lambda: str(source_path))
    monkeypatch.setattr(actions, "_legacy_arcgis_oauth_cache_path", lambda: str(other_legacy_path))
    return actions, destination_path, source_path


def test_oauth_migration_removes_legacy_only_after_successful_save(monkeypatch, tmp_path):
    """A durable destination permits removal of the source-adjacent cache."""

    actions, destination_path, source_path = _oauth_actions_with_paths(monkeypatch, tmp_path)
    source_path.write_text(
        json.dumps({"sso": {"access_token": "test-only"}, "direct": {}}),
        encoding="utf-8",
    )

    loaded = actions._load_arcgis_oauth_cache()

    assert loaded["sso"]["access_token"] == "test-only"
    assert destination_path.is_file()
    assert not source_path.exists()


def test_oauth_migration_keeps_legacy_when_destination_save_fails(monkeypatch, tmp_path):
    """Never delete the only cache copy when migration cannot be persisted."""

    actions, destination_path, source_path = _oauth_actions_with_paths(monkeypatch, tmp_path)
    source_path.write_text(
        json.dumps({"sso": {"access_token": "test-only"}, "direct": {}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(actions, "_save_arcgis_oauth_cache", lambda _payload: False)

    loaded = actions._load_arcgis_oauth_cache()

    assert loaded["sso"]["access_token"] == "test-only"
    assert not destination_path.exists()
    assert source_path.is_file()
