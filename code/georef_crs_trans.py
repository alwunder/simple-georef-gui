"""Coordinate reference system and Affine Transform helpers for the Simple Georef GUI."""

from pyproj import CRS, Transformer
import math, os, json
import numpy as np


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


def coord_transform(in_id, out_id, map_x, map_y):
    """Transform map coordinates between two EPSG definitions."""
    try:
        # Transform coordinates from one EPSG to another using pyproj
        # Get CRS definition of user input coordinates (e.g., NAD27)
        #in_crs = CRS("EPSG:4267")
        in_crs = CRS(f"EPSG:{in_id}")

        # Transform coordinates from NAD27 to TN State Plane (NAD27; feet)
        # Get CRS definition for target (map image projected coordinates; e.g., TNSPC27)
        #out_crs = CRS("EPSG:2204")
        out_crs = CRS(f"EPSG:{out_id}")

        # Transform coordinates from in_crs to out_crs
        transformer = Transformer.from_crs(in_crs, out_crs, always_xy=True)

        # Example coordinates (longitude, latitude)
        #lon, lat = -83.9232, 35.9617  # Knoxville, TN

        # Transform
        trans_x, trans_y = transformer.transform(map_x, map_y)
        print("\nTransform coordinates:")
        print(f"Original {in_crs.name}: ({map_x}, {map_y})")
        print(f"Transformed {out_crs.name}: ({trans_x}, {trans_y})")
        return trans_x, trans_y
    except Exception as exc:
        print(f"An error has occurred: {exc.args[0]}")


def convert_dms_to_dd(dms_value: str, default_direction: str | None = None) -> float:
    """Convert a DMS coordinate string (``dd mm ss.ss NSEW``) to decimal degrees.

    Parameters
    ----------
    dms_value: str
        Coordinate string containing degrees, minutes, and seconds.
    default_direction: str, optional
        Ordinal direction (``N``, ``S``, ``E``, or ``W``) to apply when none is
        present in ``dms_value``. Use this when inferring hemisphere from the
        coordinate context.
    """
    try:
        print(f"\r\nConverting DMS value '{dms_value}' to decimal degrees")
        cleaned = (dms_value.replace("°", " ")
                               .replace("'", " ")
                               .replace("\"", " ")
                               .replace("-", " "))
        parts = [p for p in cleaned.split() if p]
        direction = None
        if parts and parts[-1].upper() in ("N", "S", "E", "W"):
            direction = parts.pop().upper()
        if len(parts) < 3:
            raise ValueError("DMS value must include degrees, minutes, and seconds")

        deg_str, min_str, sec_str = parts[:3]
        for suffix in ("N", "S", "E", "W"):
            if sec_str.upper().endswith(suffix):
                direction = suffix
                sec_str = sec_str[:-1]
                break

        if direction is None and default_direction:
            direction = default_direction.upper()

        degrees = float(deg_str)
        minutes = float(min_str)
        seconds = float(sec_str)
        sign = -1 if degrees < 0 else 1
        if direction in ("S", "W"):
            sign = -1
        degrees = abs(degrees)
        minutes = abs(minutes)
        seconds = abs(seconds)
        decimal_degrees = sign * (degrees + minutes / 60 + seconds / 3600)
        print(f"Converted to decimal degrees: {decimal_degrees}")
        return decimal_degrees
    except Exception as exc:
        print(f"Error converting DMS to DD: {exc}")
        raise


"""
Helper functions for one point-scale-azimuth and least-squares affine (similarity) transformation of coordinates
"""


#@dataclass
class Inputs:
    """Container for georeferencing inputs consumed by affine solvers."""
    # Replace these constants with references to inputs from the application
    # Image size (read at image load)
    ncols: int = 2000
    nrows: int = 1500
    # One-point + scale + azimuth
    # Known control P1 (pixel i,j) and map (X,Y)
    i1: float = 500.0;
    j1: float = 600.0;
    X1: float = 300000.0;
    Y1: float = 4000000.0
    # Scale bar endpoints (pixels) & map length
    i_sb0: float = 200.0;
    j_sb0: float = 800.0;
    i_sb1: float = 600.0;
    j_sb1: float = 800.0
    Dm_scale: float = 1000.0
    map_units_per_pixel: float | None = None
    # Azimuth line endpoints (pixels) + type (drawn from origin to ordinal)
    i_az0: float = 300.0;
    j_az0: float = 900.0;
    i_az1: float = 300.0;
    j_az1: float = 500.0
    az_type: str = "NORTH"
    k: int = 1
    # Use currently loaded image path
    image_path = None
    # GCP CSV (optional): columns id,i,j,X,Y (header names flexible)
    # Use GCPs entered by user via Add Reference Point tool
    gcps = None
    use_ls: bool = False  # if True and gcps provided, solve LS instead of one-point
    worldfile_basename: str = "image"  # writes <basename>.wld
    corners_geojson_path: str = "image_corners.geojson"


def synthetic_affine_from_scale_and_azimuth(inp: Inputs):
    """Build an affine solution from one control point, scale, and azimuth."""
    try:
        required_values = (
            inp.i1,
            inp.j1,
            inp.X1,
            inp.Y1,
            inp.i_sb0,
            inp.j_sb0,
            inp.i_sb1,
            inp.j_sb1,
            inp.Dm_scale,
            inp.i_az0,
            inp.j_az0,
            inp.i_az1,
            inp.j_az1,
            inp.az_type,
        )
    except AttributeError:
        return None, None, None, None

    if any(value is None for value in required_values):
        return None, None, None, None

    dx_scale = inp.i_sb1 - inp.i_sb0
    dy_scale = inp.j_sb1 - inp.j_sb0
    Dp = math.hypot(dx_scale, dy_scale)
    if Dp == 0:
        raise ValueError("Scale bar endpoints are identical")

    map_units_per_pixel = inp.Dm_scale / Dp

    dx_az = inp.i_az1 - inp.i_az0
    dy_az = inp.j_az1 - inp.j_az0
    az_length = math.hypot(dx_az, dy_az)
    if az_length == 0:
        raise ValueError("Azimuth endpoints are identical")
    ux = dx_az / az_length
    uy = dy_az / az_length

    az_type = (inp.az_type or "").upper()
    if az_type == "NORTH":
        uN = (ux, uy)
        uE = (-uy, ux)
    elif az_type == "EAST":
        uE = (ux, uy)
        uN = (uy, -ux)
    else:
        raise ValueError("Azimuth type must be 'NORTH' or 'EAST'.")

    step_factor = getattr(inp, "k", 1) or 1
    Dp_step = step_factor * Dp
    Dm_step = step_factor * inp.Dm_scale

    i1, j1, X1, Y1 = inp.i1, inp.j1, inp.X1, inp.Y1
    i2 = i1 + Dp_step * uE[0]
    j2 = j1 + Dp_step * uE[1]
    X2 = X1 + Dm_step
    Y2 = Y1
    i3 = i1 + Dp_step * uN[0]
    j3 = j1 + Dp_step * uN[1]
    X3 = X1
    Y3 = Y1 + Dm_step

    P = np.array([[1, i1, j1], [1, i2, j2], [1, i3, j3]], float)
    Xvec = np.array([X1, X2, X3], float)
    Yvec = np.array([Y1, Y2, Y3], float)
    try:
        a0, a1, a2 = np.linalg.solve(P, Xvec)
        b0, b1, b2 = np.linalg.solve(P, Yvec)
    except np.linalg.LinAlgError as exc:
        raise ValueError(f"Failed to solve synthetic affine system: {exc}") from exc

    A = np.array([[a1, a2], [b1, b2]], float)
    q = np.array([a0, b0], float)
    ctr = {
        "P1_img": (i1, j1),
        "P2_img": (i2, j2),
        "P3_img": (i3, j3),
        "P1_map": (X1, Y1),
        "P2_map": (X2, Y2),
        "P3_map": (X3, Y3),
    }
    return A, q, ctr, map_units_per_pixel


def synth_controls(inp: Inputs):
    """Compute synthetic control points used by the one-point workflow."""
    A, q, ctr, _ = synthetic_affine_from_scale_and_azimuth(inp)
    if A is None or q is None:
        raise ValueError("Synthetic control computation failed.")
    return A, q, ctr


def ls_affine_from_gcps(ij: np.ndarray, XY: np.ndarray):
    """Solve an affine transform from 3+ control points using least squares."""
    try:
        # Solve min || M*c - X || and || M*d - Y || where M=[1,i,j]
        print(f"Solving least squares affine transform for {len(ij)} control points")
        M = np.column_stack([np.ones(len(ij)), ij[:, 0], ij[:, 1]])
        sol_x, *_ = np.linalg.lstsq(M, XY[:, 0], rcond=None)
        sol_y, *_ = np.linalg.lstsq(M, XY[:, 1], rcond=None)
        a0, a1, a2 = sol_x;
        b0, b1, b2 = sol_y
        A = np.array([[a1, a2], [b1, b2]], float);
        q = np.array([a0, b0], float)
        print(f"Affine matrix A:\n{A}")
        print(f"Translation vector q: {q}")
        return A, q
    except Exception as exc:
        print(f"Error solving LS affine transform: {exc}")
        raise


def read_gcps(array):
    """Read GCP rows from CSV data for legacy/offline affine tooling.

    This helper is not used by the Tk GUI workflow, but is kept for compatibility
    with older scripts that use this module directly.
    """
    import csv
    path = array
    ij, XY = [], []
    with open(path, newline="") as f:
        r = csv.DictReader(f)

        # attempt to be flexible with headers
        def pick(d, keys):
            for k in keys:
                if k in d: return float(d[k])
            raise KeyError(f"Missing any of {keys}")

        for row in r:
            try:
                i = pick(row, ["i", "col", "pixel_i", "x_img", "ix"])
                j = pick(row, ["j", "row", "pixel_j", "y_img", "jy"])
                X = pick(row, ["X", "x", "map_x", "easting"])
                Y = pick(row, ["Y", "y", "map_y", "northing"])
            except Exception:
                continue
            ij.append((i, j));
            XY.append((X, Y))
    if not ij:
        raise ValueError("No valid GCP rows found")
    return np.array(ij, float), np.array(XY, float)


def apply_affine(A, q, pts):
    """Apply affine matrix ``A`` and translation ``q`` to point array ``pts``."""
    try:
        print(f"Applying affine transform to {len(pts)} point(s)")
        transformed = (A @ pts.T).T + q
        print(f"Transformed points: {transformed}")
        return transformed
    except Exception as exc:
        print(f"Error applying affine transform: {exc}")
        raise


def solve_affine_from_inputs(inp: Inputs, allow_synthetic: bool = True):
    """Solve the affine transform using enabled GCPs or synthetic controls."""
    try:
        gcps = getattr(inp, "gcps", None) or []
        if inp.use_ls and len(gcps) >= 3:
            ij = np.array([[g["image_i"], g["image_j"]] for g in gcps], float)
            XY = np.array([[g["map_x"], g["map_y"]] for g in gcps], float)
            A, q = ls_affine_from_gcps(ij, XY)
            return A, q, None, "least_squares"
        if not allow_synthetic:
            return None, None, None, None
        A, q, _ctr, map_units_per_pixel = synthetic_affine_from_scale_and_azimuth(inp)
        if map_units_per_pixel is not None:
            inp.map_units_per_pixel = map_units_per_pixel
        return A, q, _ctr, "synthetic"
    except Exception as exc:
        print(f"Error solving affine from inputs: {exc}")
        return None, None, None, None


def calculate_gcp_pixel_residuals(gcps, A, q):
    """Calculate per-GCP residuals in pixel and map units for QA display."""
    residuals = {}
    if A is None or q is None:
        return residuals

    try:
        inv_A = np.linalg.inv(A)
    except Exception:
        inv_A = None

    for gcp in gcps:
        try:
            gcp_id = int(gcp.get("id"))
            ij = np.array([gcp["image_i"], gcp["image_j"]], float)
            XY = np.array([gcp["map_x"], gcp["map_y"]], float)
        except Exception:
            continue

        dx_pixels = None
        dy_pixels = None
        residual_px = None
        dx_map = None
        dy_map = None
        residual_map = None

        if inv_A is not None:
            ij_from_map = inv_A @ (XY - q)
            dx_pixels = ij[0] - ij_from_map[0]
            dy_pixels = ij[1] - ij_from_map[1]
            residual_px = math.sqrt(dx_pixels ** 2 + dy_pixels ** 2)

        try:
            XY_from_image = A @ ij + q
            dx_map = XY[0] - XY_from_image[0]
            dy_map = XY[1] - XY_from_image[1]
            residual_map = math.sqrt(dx_map ** 2 + dy_map ** 2)
        except Exception:
            dx_map = None
            dy_map = None
            residual_map = None

        residuals[gcp_id] = {
            "dx_pixels": dx_pixels,
            "dy_pixels": dy_pixels,
            "residual_px": residual_px,
            "dx_map": dx_map,
            "dy_map": dy_map,
            "residual_map": residual_map,
        }

    return residuals


def write_worldfile(A, q, basename="image_path", extension="wld", output_path=None):
    """Write a six-parameter world file and return its absolute output path."""
    a1, a2 = A[0, 0], A[0, 1]
    b1, b2 = A[1, 0], A[1, 1]
    a0, b0 = q[0], q[1]
    params = [a1, b1, a2, b2, a0, b0]  # A, D, B, E, C, F
    if output_path:
        wld_path = output_path
    else:
        cleaned_extension = extension.lstrip(".") if extension else "wld"
        wld_path = f"{basename}.{cleaned_extension}"
    with open(wld_path, "w", newline="") as f:
        for v in params:
            f.write(f"{v:.12f}\n")
    return os.path.abspath(wld_path)


def export_corners_geojson(A, q, ncols, nrows, path):
    """Export image corners as a GeoJSON polygon using the affine transform."""
    # Pixel corners: (0,0), (ncols-1,0), (ncols-1,nrows-1), (0,nrows-1)
    ij = np.array([[0, 0], [ncols - 1, 0], [ncols - 1, nrows - 1], [0, nrows - 1]], float)
    XY = apply_affine(A, q, ij)
    coords = XY.tolist()
    coords.append(coords[0])  # close ring
    gj = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {},  # Add attributes here
            "geometry": {"type": "Polygon", "coordinates": [coords]}
        }]
    }
    with open(path, "w") as f:
        json.dump(gj, f)
    return os.path.abspath(path)


def export_aoi_geojson(A, q, aoi_coords, path):
    """Export AOI pixel coordinates to GeoJSON using the affine transform."""
    # area of interest from application list of clicked points
    ij = np.array([aoi_coords], float)
    XY = apply_affine(A, q, ij)
    coords = XY.tolist()
    coords.append(coords[0])  # close ring
    gj = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {},  # Add attributes here
            "geometry": {"type": "Polygon", "coordinates": [coords]}
        }]
    }
    with open(path, "w") as f:
        json.dump(gj, f)
    return os.path.abspath(path)



def choose_transform_method():
    """Legacy affine demo entry point retained for backward compatibility."""
    inp = Inputs()
    if inp.use_ls and inp.gcps:
        ij, XY = read_gcps(inp.gcps)  # read from application inputs
        A, q = ls_affine_from_gcps(ij, XY)
        # ctr = {"P1_img":ij[0], "P2_img":ij[0], "P3_img":ij[0]}  # placeholder for plotting
    else:
        A, q, ctr = synth_controls(inp)

"""
if __name__ == "__main__":
    main()
"""
