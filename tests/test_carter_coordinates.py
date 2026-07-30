"""Tests for Tennessee Carter coordinate conversion and dialog integration."""

import pytest

from code.georef_actions import ReferencePointDialog
from code.tn_cc_converter_module import (
    carter_to_nad27,
    nad27_to_carter,
)


def test_carter_to_nad27_known_coordinate():
    coordinate = carter_to_nad27(
        section=11,
        township="2S",
        range_="47E",
        ns_feet=1750,
        ns_line="FSL",
        ew_feet=1900,
        ew_line="FWL",
    )

    assert coordinate.nad27_lat == pytest.approx(36.37147368061957)
    assert coordinate.nad27_lon == pytest.approx(-85.59354715299901)


def test_nad27_round_trip_preserves_carter_coordinate():
    nad27 = carter_to_nad27(
        section=15,
        township="2S",
        range_="48E",
        ns_feet=1500,
        ns_line="FSL",
        ew_feet=1950,
        ew_line="FEL",
    )

    carter = nad27_to_carter(nad27.nad27_lat, nad27.nad27_lon)

    assert carter.section == 15
    assert carter.township == "2S"
    assert carter.range_ == "48E"
    assert carter.ns_feet == pytest.approx(1500)
    assert carter.ns_line == "FSL"
    assert carter.ew_feet == pytest.approx(1950)
    assert carter.ew_line == "FEL"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"section": 0}, "Section must be"),
        ({"township": "20S"}, "township must be"),
        ({"range_": "47"}, "range must be"),
        ({"township": "19S", "range_": "17E"}, "outside the supported"),
        ({"ns_feet": -1}, "cannot be negative"),
        ({"ew_feet": 99999}, "exceeds this section"),
        ({"ns_line": "FS"}, "NS line must be"),
        ({"ew_line": "FE"}, "EW line must be"),
    ],
)
def test_carter_to_nad27_rejects_invalid_values(overrides, message):
    values = {
        "section": 11,
        "township": "2S",
        "range_": "47E",
        "ns_feet": 1750,
        "ns_line": "FSL",
        "ew_feet": 1900,
        "ew_line": "FWL",
    }
    values.update(overrides)

    with pytest.raises(ValueError, match=message):
        carter_to_nad27(**values)


class _StringVariableStub:
    def __init__(self, value=""):
        self.value = value

    def set(self, value):
        self.value = value

    def get(self):
        return self.value


def test_reference_dialog_populates_longitude_x_latitude_y_and_nad27():
    dialog = object.__new__(ReferencePointDialog)
    dialog.x_var = _StringVariableStub()
    dialog.y_var = _StringVariableStub()
    dialog.epsg_var = _StringVariableStub()
    dialog.display_options = [
        "2204 - TN SPC NAD27 (US ft)",
        "4267 - NAD27 (degrees)",
    ]

    dialog._populate_nad27_coordinate(
        latitude=36.37147368061957,
        longitude=-85.59354715299901,
    )

    assert dialog.x_var.get() == "-85.5935471530"
    assert dialog.y_var.get() == "36.3714736806"
    assert dialog.epsg_var.get() == "4267 - NAD27 (degrees)"
