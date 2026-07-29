"""Tests for ArcGIS Online tile publishing helpers."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from PIL.TiffImagePlugin import ImageFileDirectory_v2

from code import georef_actions as georef_actions_module
from code.georef_actions import GeoRefActions
from code.georef_tile_publish import (
    ARCGIS_ONLINE_SCALES,
    TileCacheBusyError,
    add_tile_package,
    build_web_mercator_tile_package,
    get_active_tile_cache_jobs,
    get_tile_cache_jobs,
    is_owned_hosted_tile_layer,
    normalize_service_name,
    parse_tags,
    publish_tile_package,
    replace_tile_layer,
    share_tile_layer,
    validate_arcgis_online_tiling_scheme,
    validate_publish_options,
    wait_for_tile_cache_idle,
)


def test_tile_source_geotiff_has_explicit_alpha_band(tmp_path):
    source_path = Path(tmp_path, "source.png")
    output_path = Path(tmp_path, "source_georeferenced.tif")
    Image.new("RGB", (3, 2), (0, 0, 0)).save(source_path)

    actions = object.__new__(GeoRefActions)
    actions.controller = SimpleNamespace(current_image_path=str(source_path))
    actions._build_geotiff_tiffinfo = ImageFileDirectory_v2

    actions._write_georeferenced_tiff(str(output_path))

    with Image.open(output_path) as output_image:
        assert output_image.mode == "RGBA"
        assert output_image.getchannel("A").getextrema() == (255, 255)


def test_normalize_service_name():
    assert normalize_service_name("  2026 Map: Sheet #1  ") == "layer_2026_Map_Sheet_1"
    assert normalize_service_name("Map___Sheet") == "Map_Sheet"


def test_parse_tags_deduplicates_case_insensitively():
    assert parse_tags("historic map, SimpleGeorefGUI, HISTORIC MAP") == [
        "historic map",
        "SimpleGeorefGUI",
    ]


def test_validate_publish_options_normalizes_values():
    options = validate_publish_options(
        {
            "title": "Historic Map",
            "service_name": "Historic Map Tiles",
            "tags": "historic map, georeferenced",
            "min_level": "8",
            "max_level": "18",
            "resampling": "bilinear",
        }
    )
    assert options["service_name"] == "Historic_Map_Tiles"
    assert options["tags"] == ["historic map", "georeferenced"]
    assert options["min_level"] == 8
    assert options["max_level"] == 18
    assert options["resampling"] == "BILINEAR"


def test_validate_replace_options_requires_and_normalizes_archive():
    options = validate_publish_options(
        {
            "title": "Historic Map Update",
            "service_name": "historic_map_update",
            "tags": "historic map",
            "min_level": 8,
            "max_level": 18,
            "operation_mode": "replace_existing",
            "replace_target_id": "target-item",
            "replace_target_title": "Historic Map",
            "archive_service_name": "Historic Map Archive 2026",
            "replace_item_info": True,
            "share_everyone": True,
            "group_ids": ["group-1"],
        }
    )

    assert options["archive_service_name"] == "Historic_Map_Archive_2026"
    assert options["replace_target_id"] == "target-item"
    assert options["replace_item_info"] is True
    assert options["share_everyone"] is False
    assert options["group_ids"] == []


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"title": ""}, "Layer title"),
        ({"service_name": ""}, "Service name"),
        ({"tags": ""}, "at least one tag"),
        ({"min_level": 20, "max_level": 10}, "cannot exceed"),
        ({"min_level": -1}, "between 0"),
        ({"max_level": len(ARCGIS_ONLINE_SCALES)}, "between 0"),
        (
            {"operation_mode": "replace_existing", "replace_target_id": ""},
            "Choose an existing",
        ),
    ],
)
def test_validate_publish_options_rejects_invalid_values(overrides, message):
    values = {
        "title": "Map",
        "service_name": "Map_tiles",
        "tags": "map",
        "min_level": 0,
        "max_level": 19,
    }
    values.update(overrides)
    with pytest.raises(ValueError, match=message):
        validate_publish_options(values)


class _FakeJob:
    def __init__(self, value):
        self.value = value

    def result(self):
        return self.value


class _FakeFolder:
    def __init__(self):
        self.calls = []

    def add(self, **kwargs):
        self.calls.append(kwargs)
        return _FakeJob("package-item")


class _FakeFolders:
    def __init__(self, folder):
        self.folder = folder
        self.requested_folder = None

    def get(self, folder=None):
        self.requested_folder = folder
        return self.folder


def test_add_tile_package_uses_selected_folder(tmp_path):
    package_path = Path(tmp_path, "map.tpkx")
    package_path.touch()
    folder = _FakeFolder()
    gis = type("GIS", (), {})()
    gis.content = type("Content", (), {"folders": _FakeFolders(folder)})()
    options = {
        "title": "Map",
        "tags": ["map"],
        "description": "Description",
        "snippet": "Summary",
        "folder_id": "folder-id",
    }

    item = add_tile_package(gis, str(package_path), options)

    assert item == "package-item"
    assert gis.content.folders.requested_folder == "folder-id"
    assert folder.calls[0]["item_properties"]["type"] == "Tile Package"
    assert folder.calls[0]["file"] == str(package_path)


def test_publish_and_share_forward_expected_options():
    calls = {}

    class Item:
        def publish(self, **kwargs):
            calls["publish"] = kwargs
            return self

        def share(self, **kwargs):
            calls["share"] = kwargs
            return {"success": True}

    item = Item()
    options = {
        "service_name": "Map_tiles",
        "description": "Description",
        "share_org": False,
        "share_everyone": True,
        "group_ids": ["group-1"],
    }

    assert publish_tile_package(item, options) is item
    assert calls["publish"]["file_type"] == "tilePackage"
    assert calls["publish"]["publish_parameters"]["name"] == "Map_tiles"

    assert share_tile_layer(item, options) == {"success": True}
    assert calls["share"] == {
        "everyone": True,
        "org": True,
        "groups": ["group-1"],
    }


def test_share_tile_layer_uses_current_sharing_manager_api():
    calls = {"levels": [], "groups": []}

    class GroupManager:
        @staticmethod
        def add(group_id):
            calls["groups"].append(group_id)
            return group_id != "blocked-group"

        @staticmethod
        def list():
            return []

    class SharingManager:
        groups = GroupManager()

        @property
        def sharing_level(self):
            return calls["levels"][-1] if calls["levels"] else None

        @sharing_level.setter
        def sharing_level(self, value):
            calls["levels"].append(value)

    item = type("Item", (), {"id": "tile-item", "sharing": SharingManager()})()
    result = share_tile_layer(
        item,
        {
            "share_org": True,
            "share_everyone": False,
            "group_ids": ["group-1", "blocked-group"],
        },
    )

    assert calls["levels"] == ["ORGANIZATION"]
    assert calls["groups"] == ["group-1", "blocked-group"]
    assert result == {
        "itemId": "tile-item",
        "notSharedWith": ["blocked-group"],
    }


def test_owned_hosted_tile_layer_filter():
    item = SimpleNamespace(
        type="Map Service",
        owner="map_owner",
        url="https://tiles.arcgis.com/tiles/org/rest/services/map/MapServer",
        typeKeywords=["Data", "Map Service", "Hosted Service"],
    )

    assert is_owned_hosted_tile_layer(item, "map_owner") is True
    assert is_owned_hosted_tile_layer(item, "different_owner") is False


class _FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


def test_validate_arcgis_online_tiling_scheme():
    properties = {
        "singleFusedMapCache": True,
        "tileInfo": {
            "rows": 256,
            "cols": 256,
            "origin": {"x": -20037508.342787, "y": 20037508.342787},
            "spatialReference": {"wkid": 102100, "latestWkid": 3857},
            "lods": [
                {"level": level, "scale": ARCGIS_ONLINE_SCALES[level]}
                for level in range(3)
            ],
        },
    }

    class Session:
        @staticmethod
        def get(url, params=None):
            assert url.endswith("/MapServer")
            assert params == {"f": "json"}
            return _FakeResponse(properties)

    gis = SimpleNamespace(session=Session())
    item = SimpleNamespace(url="https://tiles.example.com/rest/services/map/MapServer")

    assert validate_arcgis_online_tiling_scheme(gis, item) is True


def test_validate_tiling_scheme_rejects_feature_dependent_tile_layer():
    item = SimpleNamespace(
        url="https://tiles.example.com/rest/services/map/MapServer",
        related_items=lambda *_args: [SimpleNamespace(type="Feature Service")],
    )

    with pytest.raises(ValueError, match="associated with a hosted feature layer"):
        validate_arcgis_online_tiling_scheme(SimpleNamespace(), item)


def test_tile_cache_jobs_use_admin_endpoint_and_identify_active_work():
    calls = []

    class Session:
        @staticmethod
        def get(url, params=None):
            calls.append((url, params))
            return _FakeResponse(
                {
                    "total": 2,
                    "jobs": [
                        {"id": "finished", "status": "DONE", "type": "CACHECOOKER"},
                        {
                            "jobId": "running",
                            "jobStatus": "IN_PROGRESS",
                            "type": "CACHECOOKER",
                            "percentComplete": 42,
                        },
                    ],
                }
            )

    item = SimpleNamespace(
        url="https://tiles.arcgis.com/tiles/org/arcgis/rest/services/map/MapServer"
    )
    gis = SimpleNamespace(session=Session())

    jobs = get_tile_cache_jobs(gis, item)
    active_jobs = get_active_tile_cache_jobs(gis, item)

    assert jobs[1]["id"] == "running"
    assert jobs[1]["percent_complete"] == 42
    assert active_jobs == [jobs[1]]
    assert all(
        url.endswith("/arcgis/rest/admin/services/map/MapServer/jobs")
        for url, _params in calls
    )
    assert all(params == {"f": "json"} for _url, params in calls)


def test_wait_for_tile_cache_idle_polls_until_done(monkeypatch):
    responses = [
        {"jobs": [{"id": "cache-job", "status": "IN_PROGRESS", "percentComplete": 25}]},
        {"jobs": [{"id": "cache-job", "status": "DONE", "percentComplete": 100}]},
    ]
    messages = []

    class Session:
        @staticmethod
        def get(_url, params=None):
            assert params == {"f": "json"}
            return _FakeResponse(responses.pop(0))

    monkeypatch.setattr("code.georef_tile_publish.time.sleep", lambda _seconds: None)
    jobs = wait_for_tile_cache_idle(
        SimpleNamespace(session=Session()),
        SimpleNamespace(
            url="https://tiles.arcgis.com/tiles/org/arcgis/rest/services/map/MapServer"
        ),
        poll_interval_seconds=0,
        status_callback=messages.append,
        fail_on_latest_error=True,
    )

    assert jobs[0]["normalized_status"] == "DONE"
    assert messages == ["Waiting for ArcGIS Online tile cache processing (25%)..."]


def test_wait_for_tile_cache_idle_reports_failed_new_cache():
    gis = SimpleNamespace(
        session=SimpleNamespace(
            get=lambda *_args, **_kwargs: _FakeResponse(
                {"jobs": [{"id": "cache-job", "status": "FAILED"}]}
            )
        )
    )
    item = SimpleNamespace(
        url="https://tiles.arcgis.com/tiles/org/arcgis/rest/services/map/MapServer"
    )

    with pytest.raises(RuntimeError, match="cache-job.*FAILED"):
        wait_for_tile_cache_idle(gis, item, fail_on_latest_error=True)


def test_replace_tile_layer_uses_authenticated_session():
    calls = {}

    class Session:
        @staticmethod
        def post(url, data=None):
            calls["url"] = url
            calls["data"] = data
            return _FakeResponse({"success": True})

    gis = SimpleNamespace(
        url="https://example.maps.arcgis.com",
        users=SimpleNamespace(me=SimpleNamespace(username="map owner@example.com")),
        session=Session(),
    )
    result = replace_tile_layer(
        gis,
        SimpleNamespace(id="target-item"),
        SimpleNamespace(id="update-item"),
        "Historic Map Archive",
        replace_item_info=True,
    )

    assert result == {"success": True}
    assert calls["url"].endswith(
        "/sharing/rest/content/users/map%20owner%40example.com/replaceService"
    )
    assert calls["data"] == {
        "toReplaceItemId": "target-item",
        "replacementItemId": "update-item",
        "replacedServiceName": "Historic_Map_Archive",
        "replaceMetadata": "true",
        "createNewItem": "false",
        "f": "json",
    }


def test_new_publish_waits_for_cache_before_sharing_and_deleting_package(
    monkeypatch,
):
    actions = object.__new__(GeoRefActions)
    actions._write_georeferenced_tiff = lambda output_path: Path(output_path).touch()
    events = []
    package_item = SimpleNamespace(
        id="package-item",
        delete=lambda: events.append("delete-package") or True,
    )
    tile_item = SimpleNamespace(id="tile-item")

    def fake_build(_arcpy, _source, workspace, *_args, **_kwargs):
        package_path = Path(workspace, "new.tpkx")
        package_path.touch()
        return str(package_path)

    def fake_wait(_gis, item, **kwargs):
        assert item is tile_item
        assert kwargs["fail_on_latest_error"] is True
        events.append("wait-cache")
        return []

    def fake_share(item, _options):
        assert item is tile_item
        events.append("share")
        return {"success": True}

    monkeypatch.setattr(georef_actions_module, "build_web_mercator_tile_package", fake_build)
    monkeypatch.setattr(
        georef_actions_module,
        "add_tile_package",
        lambda *_args: package_item,
    )
    monkeypatch.setattr(
        georef_actions_module,
        "publish_tile_package",
        lambda *_args: tile_item,
    )
    monkeypatch.setattr(georef_actions_module, "wait_for_tile_cache_idle", fake_wait)
    monkeypatch.setattr(georef_actions_module, "share_tile_layer", fake_share)
    options = {
        "service_name": "new_service",
        "min_level": 8,
        "max_level": 18,
        "resampling": "BILINEAR",
        "operation_mode": "publish_new",
        "delete_source_package": True,
    }

    result = actions._publish_web_tile_worker(SimpleNamespace(), object(), options)

    assert result["tile_layer_item"] is tile_item
    assert result["source_deleted"] is True
    assert events == ["wait-cache", "share", "delete-package"]


def test_publish_worker_replaces_target_without_changing_sharing(monkeypatch):
    actions = object.__new__(GeoRefActions)
    actions._write_georeferenced_tiff = lambda output_path: Path(output_path).touch()
    deleted_items = []
    package_item = SimpleNamespace(
        id="package-item",
        delete=lambda **kwargs: deleted_items.append(("package-item", kwargs)) or True,
    )
    update_item = SimpleNamespace(
        id="update-item",
        delete=lambda **kwargs: deleted_items.append(("update-item", kwargs)) or True,
    )
    target_item = SimpleNamespace(id="target-item")
    calls = {}

    def fake_build(_arcpy, _source, workspace, *_args, **_kwargs):
        package_path = Path(workspace, "update.tpkx")
        package_path.touch()
        return str(package_path)

    monkeypatch.setattr(georef_actions_module, "build_web_mercator_tile_package", fake_build)
    monkeypatch.setattr(
        georef_actions_module,
        "add_tile_package",
        lambda _gis, _path, _options: package_item,
    )
    monkeypatch.setattr(
        georef_actions_module,
        "publish_tile_package",
        lambda _package, _options: update_item,
    )
    monkeypatch.setattr(
        georef_actions_module,
        "wait_for_tile_cache_idle",
        lambda *_args, **_kwargs: [],
    )

    def fake_replace(_gis, target_id, update, archive_name, replace_item_info=False):
        calls["replace"] = (
            target_id,
            update.id,
            archive_name,
            replace_item_info,
        )
        return {"success": True}

    monkeypatch.setattr(georef_actions_module, "replace_tile_layer", fake_replace)
    monkeypatch.setattr(
        georef_actions_module,
        "share_tile_layer",
        lambda *_args: pytest.fail("Replacement must preserve target sharing."),
    )
    gis = SimpleNamespace(
        content=SimpleNamespace(
            get=lambda item_id: {
                "target-item": target_item,
                "update-item": update_item,
            }.get(item_id)
        )
    )
    options = {
        "service_name": "update_service",
        "min_level": 8,
        "max_level": 18,
        "resampling": "BILINEAR",
        "operation_mode": "replace_existing",
        "replace_target_id": "target-item",
        "archive_service_name": "target_archive",
        "replace_item_info": True,
        "delete_source_package": False,
    }

    result = actions._publish_web_tile_worker(gis, object(), options)

    assert result["tile_layer_item"] is target_item
    assert result["archive_item_id"] == "update-item"
    assert result["replacement_result"] == {"success": True}
    assert result["sharing_result"] is None
    assert result["archive_deleted"] is True
    assert result["source_deleted"] is True
    assert deleted_items == [
        ("update-item", {}),
        ("package-item", {}),
    ]
    assert calls["replace"] == (
        "target-item",
        "update-item",
        "target_archive",
        True,
    )


def test_publish_worker_retries_same_update_when_arcgis_reports_active_jobs(
    monkeypatch,
):
    actions = object.__new__(GeoRefActions)
    actions._write_georeferenced_tiff = lambda output_path: Path(output_path).touch()
    package_item = SimpleNamespace(id="package-item", delete=lambda **_kwargs: True)
    update_item = SimpleNamespace(id="update-item", delete=lambda **_kwargs: True)
    target_item = SimpleNamespace(id="target-item")
    calls = {"add": 0, "publish": 0, "replace": 0, "wait": []}

    def fake_build(_arcpy, _source, workspace, *_args, **_kwargs):
        package_path = Path(workspace, "update.tpkx")
        package_path.touch()
        return str(package_path)

    def fake_add(*_args):
        calls["add"] += 1
        return package_item

    def fake_publish(*_args):
        calls["publish"] += 1
        return update_item

    def fake_wait(_gis, item, **_kwargs):
        calls["wait"].append(item.id)
        return []

    def fake_replace(*_args, **_kwargs):
        calls["replace"] += 1
        if calls["replace"] == 1:
            raise RuntimeError("One or more jobs are active in this service.")
        return {"success": True}

    monkeypatch.setattr(georef_actions_module, "build_web_mercator_tile_package", fake_build)
    monkeypatch.setattr(georef_actions_module, "add_tile_package", fake_add)
    monkeypatch.setattr(georef_actions_module, "publish_tile_package", fake_publish)
    monkeypatch.setattr(georef_actions_module, "wait_for_tile_cache_idle", fake_wait)
    monkeypatch.setattr(georef_actions_module, "replace_tile_layer", fake_replace)
    monkeypatch.setattr(georef_actions_module.time, "sleep", lambda _seconds: None)
    gis = SimpleNamespace(
        content=SimpleNamespace(
            get=lambda item_id: update_item if item_id == "update-item" else target_item
        )
    )
    options = {
        "service_name": "update_service",
        "min_level": 8,
        "max_level": 18,
        "resampling": "BILINEAR",
        "operation_mode": "replace_existing",
        "replace_target_id": "target-item",
        "archive_service_name": "target_archive",
        "replace_item_info": False,
        "delete_source_package": False,
    }

    result = actions._publish_web_tile_worker(gis, object(), options)

    assert result["replacement_result"] == {"success": True}
    assert calls["add"] == 1
    assert calls["publish"] == 1
    assert calls["replace"] == 2
    assert calls["wait"] == [
        "update-item",
        "target-item",
        "update-item",
        "target-item",
    ]


def test_preflight_rejects_busy_target_before_checking_service_names(monkeypatch):
    actions = object.__new__(GeoRefActions)
    target_item = SimpleNamespace(
        id="target-item",
        type="Map Service",
        owner="map_owner",
        url="https://tiles.arcgis.com/tiles/org/arcgis/rest/services/map/MapServer",
        typeKeywords=["Hosted Service"],
    )
    content = SimpleNamespace(
        get=lambda _item_id: target_item,
        is_service_name_available=lambda *_args: pytest.fail(
            "Busy targets must stop preflight before service-name checks."
        ),
    )
    gis = SimpleNamespace(
        content=content,
        users=SimpleNamespace(me=SimpleNamespace(username="map_owner")),
    )
    monkeypatch.setattr(
        georef_actions_module,
        "validate_arcgis_online_tiling_scheme",
        lambda *_args: True,
    )
    monkeypatch.setattr(
        georef_actions_module,
        "get_active_tile_cache_jobs",
        lambda *_args: [{"id": "job-id", "status": "IN_PROGRESS"}],
    )
    options = {
        "operation_mode": "replace_existing",
        "replace_target_id": "target-item",
        "service_name": "update_service",
        "archive_service_name": "archive_service",
    }

    with pytest.raises(TileCacheBusyError, match="No package or hosted layer was created"):
        actions._preflight_web_tile_publish(gis, options)


def test_publish_destinations_page_tile_search_without_bulk_workers():
    search_calls = []
    tile_item = SimpleNamespace(
        id="tile-item",
        title="Production Tiles",
        type="Map Service",
        owner="map_owner",
        url="https://tiles.arcgis.com/tiles/org/rest/services/Production/MapServer",
        typeKeywords=["Map Service", "Hosted Service"],
    )

    class Content:
        folders = SimpleNamespace(
            list=lambda owner=None: [
                SimpleNamespace(
                    properties={"id": "Root Folder", "name": "Root Folder"},
                    name="Root Folder",
                )
            ]
        )

        @staticmethod
        def advanced_search(**kwargs):
            search_calls.append(kwargs)
            if kwargs["start"] == 1:
                return {"results": [tile_item], "nextStart": 101}
            return {"results": [], "nextStart": -1}

        @staticmethod
        def search(**_kwargs):
            pytest.fail("The warning-prone bulk search path must not be used.")

    user = SimpleNamespace(username="map_owner", groups=[])
    gis = SimpleNamespace(
        users=SimpleNamespace(me=user),
        content=Content(),
    )
    actions = object.__new__(GeoRefActions)

    folders, groups, tile_layers = actions._get_arcgis_publish_destinations(gis)

    assert folders == [{"id": "", "label": "My Content (root)"}]
    assert groups == []
    assert tile_layers[0]["id"] == "tile-item"
    assert [call["start"] for call in search_calls] == [1, 101]
    assert all(call["max_items"] == 100 for call in search_calls)


def test_build_tile_package_uses_web_mercator_and_online_scheme(tmp_path):
    calls = {}

    class Result:
        def __init__(self, output):
            self.output = output

        def getOutput(self, _index):
            return self.output

    class Management:
        def ProjectRaster(self, *args, **kwargs):
            calls["project"] = (args, kwargs)

        def ManageTileCache(self, *args, **kwargs):
            calls["cache"] = (args, kwargs)
            return Result(str(Path(tmp_path, "cache", "Map_cache")))

        def ExportTileCache(self, *args, **kwargs):
            calls["export"] = (args, kwargs)
            package_path = Path(tmp_path, "Map.tpkx")
            package_path.touch()
            return Result(str(package_path))

    class ArcPy:
        management = Management()

        @staticmethod
        def SpatialReference(wkid):
            return f"SR:{wkid}"

        @staticmethod
        def Describe(_path):
            return type("Description", (), {"spatialReference": "source-sr", "extent": "extent"})()

        @staticmethod
        def ListTransformations(*_args):
            return ["best-transform"]

    class GdalDataset:
        RasterCount = 4

        @staticmethod
        def FlushCache():
            calls["flushed"] = True

    class Gdal:
        config_value = None

        @staticmethod
        def UseExceptions():
            calls["gdal_exceptions"] = True

        @classmethod
        def GetConfigOption(cls, _name):
            return cls.config_value

        @classmethod
        def SetConfigOption(cls, name, value):
            calls.setdefault("gdal_config", []).append((name, value))
            cls.config_value = value

        @staticmethod
        def Open(_path):
            return GdalDataset()

        @staticmethod
        def TranslateOptions(**kwargs):
            calls["translate_options"] = kwargs
            return kwargs

        @staticmethod
        def Translate(output_path, source_path, options=None):
            calls["translate"] = (output_path, source_path, options)
            Path(output_path).touch()
            return GdalDataset()

    package_path = build_web_mercator_tile_package(
        ArcPy(),
        "source.tif",
        str(tmp_path),
        "Map",
        8,
        18,
        gdal_module=Gdal,
    )

    assert package_path == str(Path(tmp_path, "Map.tpkx"))
    assert calls["project"][0][2] == "SR:3857"
    assert calls["project"][1]["geographic_transform"] == "best-transform"
    assert calls["translate_options"]["bandList"] == [1, 2, 3]
    assert calls["translate_options"]["maskBand"] == 4
    assert calls["translate"][1] == str(Path(tmp_path, "web_mercator_rgba.tif"))
    assert calls["cache"][0][3] == str(Path(tmp_path, "web_mercator.tif"))
    assert calls["cache"][0][4] == "ARCGISONLINE_SCHEME"
    assert calls["cache"][1]["min_cached_scale"] == str(ARCGIS_ONLINE_SCALES[8])
    assert calls["cache"][1]["max_cached_scale"] == str(ARCGIS_ONLINE_SCALES[18])
    assert calls["cache"][1]["ready_to_serve_format"] == "NON_READY_TO_SERVE_FORMAT"
    assert calls["export"][0][3:5] == ("TILE_PACKAGE_TPKX", "COMPACT_V2")
