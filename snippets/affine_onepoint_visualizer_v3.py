
import math, csv, os, json
from dataclasses import dataclass
from typing import Optional
import numpy as np
import matplotlib.pyplot as plt

@dataclass
class Inputs:
    # preview grid size
    N=20

    # image size (ncols, nrows)
    ncols=9700
    nrows=12068

    # one control point (image -> map)
    i1=1620; j1=8578; X1=2590000; Y1=780000

    # scale bar (pixels) + map distance
    i_sb0 = 4234; j_sb0=10245; i_sb1=5229; j_sb1=10247
    Dm_scale = 5000

    # azimuth line (pixels), AzType=NORTH (clicked bottom->top is best)
    i_az0=1620; j_az0=8578; i_az1=1665; j_az1=6577
    az_type="NORTH"
    k=1  # step count doesn't change the solution (both pixel and map step scale by k)

    # LS mode OFF (tests the one-point method)
    #use_ls=False
    #gcp_csv=None
    use_ls=True
    gcp_csv="gcps/gcps2.csv"

    # outputs
    worldfile_basename="world_files/my_scan_ls2"                # -> my_scan.wld
    corners_geojson_path="json/my_scan_corners_ls2.geojson"

def az_unit_vectors(i0,j0,i1,j1, az_type):
    dx, dy = i1-i0, j1-j0
    L = (dx*dx + dy*dy)**0.5
    if L == 0: raise ValueError("Azimuth endpoints are identical")
    ux, uy = dx/L, dy/L
    if az_type.upper()=="NORTH":
        uN = np.array([ux, uy]); uE = np.array([-uy, ux])
    else:
        uE = np.array([ux, uy]); uN = np.array([ uy,-ux])
    return uE, uN

def synth_controls(inp: Inputs):
    dxs, dys = inp.i_sb1-inp.i_sb0, inp.j_sb1-inp.j_sb0
    Dp = (dxs*dxs + dys*dys)**0.5
    if Dp == 0: raise ValueError("Scale bar endpoints are identical")
    Dp_step, Dm_step = inp.k*Dp, inp.k*inp.Dm_scale
    uE,uN = az_unit_vectors(inp.i_az0, inp.j_az0, inp.i_az1, inp.j_az1, inp.az_type)
    i1,j1,X1,Y1 = inp.i1,inp.j1,inp.X1,inp.Y1
    i2,j2 = i1 + Dp_step*uE[0], j1 + Dp_step*uE[1]
    i3,j3 = i1 + Dp_step*uN[0], j1 + Dp_step*uN[1]
    X2,Y2 = X1 + Dm_step, Y1
    X3,Y3 = X1, Y1 + Dm_step
    P = np.array([[1,i1,j1],[1,i2,j2],[1,i3,j3]], float)
    Xv, Yv = np.array([X1,X2,X3], float), np.array([Y1,Y2,Y3], float)
    a0,a1,a2 = np.linalg.solve(P,Xv); b0,b1,b2 = np.linalg.solve(P,Yv)
    A = np.array([[a1,a2],[b1,b2]], float); q = np.array([a0,b0], float)
    return A,q

def ls_affine_from_gcps(path: str):
    with open(path, newline="") as f:
        r = csv.DictReader(f)
        ij, XY = [], []
        for row in r:
            try:
                i = float(row.get("i", row.get("col", row.get("pixel_i", row.get("x_img", row.get("ix"))))))
                j = float(row.get("j", row.get("row", row.get("pixel_j", row.get("y_img", row.get("jy"))))))
                X = float(row.get("X", row.get("x", row.get("map_x", row.get("easting")))))
                Y = float(row.get("Y", row.get("y", row.get("map_y", row.get("northing")))))
            except Exception:
                continue
            ij.append((i,j)); XY.append((X,Y))
    if not ij: raise ValueError("No valid GCP rows")
    ij = np.array(ij,float); XY = np.array(XY,float)
    M = np.column_stack([np.ones(len(ij)), ij[:,0], ij[:,1]])
    solx, *_ = np.linalg.lstsq(M, XY[:,0], rcond=None)
    soly, *_ = np.linalg.lstsq(M, XY[:,1], rcond=None)
    a0,a1,a2 = solx; b0,b1,b2 = soly
    A = np.array([[a1,a2],[b1,b2]], float); q = np.array([a0,b0], float)
    return A,q

def apply_affine(A,q,pts):
    return (A @ pts.T).T + q

def write_worldfile(A,q, basename):
    a1,a2 = A[0,0],A[0,1]; b1,b2=A[1,0],A[1,1]; a0,b0=q[0],q[1]
    params=[a1,b1,a2,b2,a0,b0]
    path=f"{basename}.wld"
    with open(path,"w") as f:
        for v in params: f.write(f"{v:.12f}\n")
    return os.path.abspath(path)

def export_corners_geojson(A,q,ncols,nrows,path):
    ij = np.array([[0,0],[ncols-1,0],[ncols-1,nrows-1],[0,nrows-1]], float)
    XY = apply_affine(A,q,ij).tolist(); XY.append(XY[0])
    gj={"type":"FeatureCollection","features":[{"type":"Feature","properties":{},"geometry":{"type":"Polygon","coordinates":[XY]}}]}
    with open(path,"w") as f: json.dump(gj,f)
    return os.path.abspath(path)

def main():
    inp = Inputs()
    if inp.use_ls and inp.gcp_csv:
        A,q = ls_affine_from_gcps(inp.gcp_csv)
    else:
        A,q = synth_controls(inp)
    # outputs
    write_worldfile(A,q, inp.worldfile_basename)
    export_corners_geojson(A,q, inp.ncols, inp.nrows, inp.corners_geojson_path)
    """# quick preview grid
    import numpy as np
    ij = np.array([(i,j) for j in range(inp.N) for i in range(inp.N)], float)
    XY = apply_affine(A,q,ij)
    with open("grid_map_coords.csv","w",newline="") as f:
        w = csv.writer(f); w.writerow(["i","j","X","Y"])
        for (i,j),(X,Y) in zip(ij, XY): w.writerow([i,j,X,Y])"""
    #print("Done. Wrote world file, corners GeoJSON, and grid_map_coords.csv.")
    print("Done. Wrote world file and corners GeoJSON")

if __name__=="__main__":
    main()
