"""Coordinate reference system helpers for the Simple Georef GUI."""

from pyproj import CRS


def epsg_pyproj(crs_id):
    """Return ``(CRS name, unit)`` for the provided EPSG/WKID.

    Parameters
    ----------
    crs_id: str or int
        EPSG identifier accepted by :func:`pyproj.CRS.from_user_input`.
    """
    try:
        epsg_crs = CRS.from_user_input(crs_id)
        epsg_cs_json = epsg_crs.coordinate_system.to_json_dict()
        print("Coord System info (pyproj):")
        print(f"EPSG          : {crs_id}")
        print(f"Name          : {epsg_crs.name}")
        print(f"Bounds (WSEN) : {epsg_crs.area_of_use.bounds}")
        print("Axis Info:")
        cs_orient, cs_abbrev, cs_units = [], [], []
        for item in epsg_cs_json["axis"]:
            cs_orient.append(str(item["direction"]))
            cs_abbrev.append(str(item["abbreviation"]))
            try:
                cs_units.append(str(item["unit"]["name"]))
            except TypeError:
                cs_units.append(str(item["unit"]))
        seen = set()
        cs_unit = [x for i, x in enumerate(cs_units) if x not in seen and not seen.add(x)]
        print(f"  Orientations  : {cs_orient}")
        print(f"  Abbreviations : {cs_abbrev}")
        print(f"  Unit          : {cs_unit}")
        return epsg_crs.name, cs_unit[0]
    except Exception as exc:  # pragma: no cover - behaviour mirrors legacy script
        print(f"An error has occurred: {exc.args[0]}")
