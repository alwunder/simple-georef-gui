import os
import json
import tkinter as tk
from tkinter import ttk, messagebox
import multiprocessing as mp

# TGS Index map (public, no auth required)
WEBMAP_ITEM_ID = "19f77856107a40c3a15064361f14d280"
# Georeferencing map with grids and parcels (Auth required)
#WEBMAP_ITEM_ID = "96eda70c76a74c05be5e666dd6f0d14a"


# Optional: pyproj for CRS + ellipsoid names
try:
    from pyproj import CRS
except Exception:
    CRS = None


def crs_label_from_wkid(wkid) -> str:
    """
    Returns: "CRS Name — EllipsoidName" or "" if unknown/unavailable.
    """
    if CRS is None:
        return ""
    try:
        wkid_int = int(wkid)
    except Exception:
        return ""

    try:
        crs = CRS.from_epsg(wkid_int)
        name = crs.name or ""
        ellps = getattr(crs.ellipsoid, "name", "") or ""
        if name and ellps:
            return f"{name} — {ellps}"
        return name or ellps or ""
    except Exception:
        return ""



class ArcGISLoginDialog(tk.Toplevel):
    """
    Minimal login dialog for test harness.
    Prompts for Portal URL, username, and password and returns an ArcGIS token.
    """

    def __init__(self, parent, portal_url="https://tdec.maps.arcgis.com", username=""):
        super().__init__(parent)
        self.title("ArcGIS Online Sign In")
        self.transient(parent)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        self.result = None

        self.portal_var = tk.StringVar(value=portal_url)
        self.username_var = tk.StringVar(value=username)
        self.password_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="Enter credentials and click Sign In.")

        frm = ttk.Frame(self, padding=10)
        frm.grid(row=0, column=0, sticky="nsew")
        frm.columnconfigure(1, weight=1)

        ttk.Label(frm, text="Portal URL:").grid(row=0, column=0, sticky="e", padx=(0, 8), pady=4)
        ttk.Entry(frm, textvariable=self.portal_var, width=44).grid(row=0, column=1, sticky="ew", pady=4)

        ttk.Label(frm, text="Username:").grid(row=1, column=0, sticky="e", padx=(0, 8), pady=4)
        ttk.Entry(frm, textvariable=self.username_var, width=34).grid(row=1, column=1, sticky="w", pady=4)

        ttk.Label(frm, text="Password:").grid(row=2, column=0, sticky="e", padx=(0, 8), pady=4)
        ttk.Entry(frm, textvariable=self.password_var, width=34, show="*").grid(row=2, column=1, sticky="w", pady=4)

        ttk.Label(frm, textvariable=self.status_var, foreground="#1f4f82", wraplength=420, justify="left").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )

        btns = ttk.Frame(frm)
        btns.grid(row=4, column=0, columnspan=2, sticky="e", pady=(12, 0))
        self.btn_signin = ttk.Button(btns, text="Sign In", command=self._on_ok)
        self.btn_signin.grid(row=0, column=0, padx=(0, 8))
        ttk.Button(btns, text="Cancel", command=self._on_cancel).grid(row=0, column=1)

        self.bind("<Return>", lambda _e: self._on_ok())
        self.bind("<Escape>", lambda _e: self._on_cancel())

        self.grab_set()
        self.after(20, lambda: self.focus_force())

    def _set_status(self, msg: str):
        self.status_var.set(msg)
        self.update_idletasks()

    def _on_ok(self):
        portal_url = (self.portal_var.get() or "").strip()
        username = (self.username_var.get() or "").strip()
        password = self.password_var.get()

        if not portal_url or not username or not password:
            messagebox.showerror("Sign In", "Portal URL, username, and password are required.")
            return

        self.btn_signin.configure(state="disabled")
        self._set_status(f"Signing in to {portal_url} as {username}...")

        try:
            from arcgis.gis import GIS
            gis = GIS(portal_url, username, password)
            _ = gis.users.me  # force auth
            token = getattr(getattr(gis, "_con", None), "token", None)
            resolved_username = getattr(gis.users.me, "username", username)

            if not token:
                raise RuntimeError("Signed in, but could not retrieve token from GIS session.")

            self.result = {
                "portal_url": portal_url,
                "username": resolved_username,
                "token": token,
            }
            self.destroy()
        except Exception as exc:
            self._set_status(f"Sign-in failed: {exc}")
            messagebox.showerror("ArcGIS Online", f"Unable to sign in: {exc}")
            self.btn_signin.configure(state="normal")

    def _on_cancel(self):
        self.result = None
        self.destroy()

    @classmethod
    def prompt(cls, parent, portal_url="https://tdec.maps.arcgis.com", username=""):
        dlg = cls(parent, portal_url=portal_url, username=username)
        parent.wait_window(dlg)
        return dlg.result

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Tk → Map Coordinate Picker (separate process)")
        self.geometry("980x350")

        # Status + raw values
        self.status_var = tk.StringVar(value="Ready.")

        # ArcGIS Online auth (optional)
        self.portal_url = "https://tdec.maps.arcgis.com"
        self.agol_username = ""
        self.agol_token = None
        self.x_var = tk.StringVar(value="")
        self.y_var = tk.StringVar(value="")
        self.view_sr_var = tk.StringVar(value="")

        # Source (map) SR info
        self.src_wkid_var = tk.StringVar(value="")
        self.src_sr_name_var = tk.StringVar(value="")  # "Projection — Ellipsoid"

        # Destination (WGS84) SR info
        self.dst_wkid_var = tk.StringVar(value="4326")
        self.dst_sr_name_var = tk.StringVar(value=crs_label_from_wkid(4326) or "WGS 84")

        # Lat/Lon
        self.lat_var = tk.StringVar(value="")
        self.lon_var = tk.StringVar(value="")

        self._build_ui()

        self.proc = None
        self.conn = None

        self.after(100, self._poll_ipc)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(0, weight=1)

        # Buttons row
        btns = ttk.Frame(frm)
        btns.grid(row=0, column=0, sticky="w")

        ttk.Button(btns, text="Open Map Picker", command=self.open_map_picker).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(btns, text="Sign In (AGOL)", command=self.sign_in_agol).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(btns, text="Sign Out", command=self.sign_out_agol).grid(row=0, column=2)

        # Two labeled sections: Source and Destination
        body = ttk.Frame(frm)
        body.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        body.columnconfigure(0, weight=1)

        src = ttk.LabelFrame(body, text="Source (Map Coordinates)", padding=10)
        dst = ttk.LabelFrame(body, text="Destination (WGS84 Geographic)", padding=10)
        src.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        dst.grid(row=1, column=0, sticky="ew")

        for g in (src, dst):
            g.columnconfigure(1, weight=1)
            g.columnconfigure(3, weight=1)

        def ro_entry(parent, var, width=38):
            e = ttk.Entry(parent, textvariable=var, width=width)
            e.state(["readonly"])
            return e

        # --- Source grid ---
        ttk.Label(src, text="X:").grid(row=0, column=0, sticky="w", padx=(0, 6), pady=2)
        ro_entry(src, self.x_var).grid(row=0, column=1, sticky="ew", pady=2)

        ttk.Label(src, text="Y:").grid(row=0, column=2, sticky="w", padx=(18, 6), pady=2)
        ro_entry(src, self.y_var).grid(row=0, column=3, sticky="ew", pady=2)

        ttk.Label(src, text="WKID:").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=2)
        ro_entry(src, self.src_wkid_var).grid(row=1, column=1, sticky="ew", pady=2)

        ttk.Label(src, text="Projection / Ellipsoid:").grid(row=1, column=2, sticky="w", padx=(18, 6), pady=2)
        ro_entry(src, self.src_sr_name_var, width=64).grid(row=1, column=3, sticky="ew", pady=2)

        # --- Destination grid ---
        ttk.Label(dst, text="Lon:").grid(row=0, column=0, sticky="w", padx=(0, 6), pady=2)
        ro_entry(dst, self.lon_var).grid(row=0, column=1, sticky="ew", pady=2)

        ttk.Label(dst, text="Lat:").grid(row=0, column=2, sticky="w", padx=(18, 6), pady=2)
        ro_entry(dst, self.lat_var).grid(row=0, column=3, sticky="ew", pady=2)

        ttk.Label(dst, text="WKID:").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=2)
        ro_entry(dst, self.dst_wkid_var).grid(row=1, column=1, sticky="ew", pady=2)

        ttk.Label(dst, text="Projection / Ellipsoid:").grid(row=1, column=2, sticky="w", padx=(18, 6), pady=2)
        ro_entry(dst, self.dst_sr_name_var, width=64).grid(row=1, column=3, sticky="ew", pady=2)

        # View SR raw JSON (from JS)
        ttk.Label(frm, text="View spatial reference (from JS):").grid(row=2, column=0, sticky="w", pady=(12, 0))
        ttk.Entry(frm, textvariable=self.view_sr_var, width=140, state="readonly").grid(row=3, column=0, sticky="ew")

        # Status
        ttk.Label(frm, text="Status:").grid(row=4, column=0, sticky="w", pady=(12, 3))
        ttk.Label(frm, textvariable=self.status_var, wraplength=950).grid(row=5, column=0, sticky="ew", pady=(0, 6))

    def set_status(self, msg: str):
        self.status_var.set(msg)


    def sign_in_agol(self):
        """Prompt for AGOL/Portal credentials and cache a short-lived token for the map picker (Option A)."""
        result = ArcGISLoginDialog.prompt(self, portal_url=self.portal_url, username=self.agol_username)
        if not result:
            self.set_status("Sign-in cancelled.")
            return

        self.portal_url = result.get("portal_url") or self.portal_url
        self.agol_username = result.get("username") or self.agol_username
        self.agol_token = result.get("token")
        if self.agol_token:
            self.set_status(f"Signed in to {self.portal_url} as {self.agol_username}.")
        else:
            self.set_status("Signed in, but no token returned (unexpected).")

    def sign_out_agol(self):
        self.agol_token = None
        self.agol_username = ""
        self.set_status("Signed out (token cleared).")

    def open_map_picker(self):
        # If a previous picker process died (or was closed), clear it.
        if self.proc and not self.proc.is_alive():
            try:
                self.proc.join(timeout=0.2)
            except Exception:
                pass
            self.proc = None
            self.conn = None

        if self.proc and self.proc.is_alive():
            self.set_status("Map picker already running.")
            return

        parent_conn, child_conn = mp.Pipe(duplex=True)
        self.conn = parent_conn

        here = os.path.dirname(os.path.abspath(__file__))
        map_html_path = os.path.join(here, "map_OptionA_reset_v2d.html")

        from map_picker_OptionA_reset_v2d import run_map_picker  # import here for Windows spawn safety

        self.proc = mp.Process(
            target=run_map_picker,
            args=(child_conn, map_html_path, WEBMAP_ITEM_ID, self.portal_url, self.agol_token),
            daemon=True,
        )
        self.proc.start()
        self.set_status("Map picker starting...")

    def close_map_picker(self):
        if self.conn:
            try:
                self.conn.send({"type": "command", "name": "close"})
            except Exception:
                pass

        if self.proc and self.proc.is_alive():
            self.after(300, self._terminate_if_still_alive)

    def _terminate_if_still_alive(self):
        if self.proc and self.proc.is_alive():
            try:
                self.proc.terminate()
            except Exception:
                pass
        self.proc = None
        self.conn = None
        self.set_status("Map picker closed.")

    def _poll_ipc(self):
        try:
            if self.conn:
                while self.conn.poll():
                    msg = self.conn.recv()
                    self._handle_msg(msg)
        except Exception as e:
            self.set_status(f"IPC error: {e}")

        self.after(100, self._poll_ipc)

    def _handle_msg(self, msg: dict):
        mtype = msg.get("type")

        if mtype == "ready":
            view_sr = msg.get("view_sr")
            self.view_sr_var.set(json.dumps(view_sr, ensure_ascii=False))
            self.set_status(f"Map ready. view_sr={view_sr}")

        elif mtype == "click":
            # Support both flat payloads and future nested payloads
            if "source" in msg or "dest" in msg:
                src = msg.get("source") or {}
                dst = msg.get("dest") or {}
                x = src.get("x")
                y = src.get("y")
                wkid = src.get("wkid")
                lon = dst.get("lon")
                lat = dst.get("lat")
                view_sr = msg.get("view_sr")
            else:
                x = msg.get("x")
                y = msg.get("y")
                wkid = msg.get("wkid")
                lon = msg.get("lon")
                lat = msg.get("lat")
                view_sr = msg.get("view_sr")

            # Set numeric fields (keep formatting simple but readable)
            self.x_var.set("" if x is None else f"{x:.3f}" if isinstance(x, (int, float)) else str(x))
            self.y_var.set("" if y is None else f"{y:.3f}" if isinstance(y, (int, float)) else str(y))

            self.lon_var.set("" if lon is None else f"{lon:.6f}" if isinstance(lon, (int, float)) else str(lon))
            self.lat_var.set("" if lat is None else f"{lat:.6f}" if isinstance(lat, (int, float)) else str(lat))

            # WKID and labels
            self.src_wkid_var.set("" if wkid is None else str(wkid))
            self.src_sr_name_var.set(crs_label_from_wkid(wkid) if wkid is not None else "")

            # Destination is always WGS84 here
            self.dst_wkid_var.set("4326")
            if not self.dst_sr_name_var.get():
                self.dst_sr_name_var.set(crs_label_from_wkid(4326) or "WGS 84")

            # Keep view SR visible too
            if view_sr is not None:
                self.view_sr_var.set(json.dumps(view_sr, ensure_ascii=False))

            self.set_status(
                f"Last click received. src_wkid={wkid}  x={x} y={y}  lon={lon} lat={lat}"
            )

        elif mtype == "console":
            # If you are forwarding JS console logs, you can print them here or append to a text widget.
            level = msg.get("level", "INFO")
            message = msg.get("message", "")
            print(f"[MAP {level}] {message}")

        elif mtype == "error":
            self.set_status(f"Map picker error: {msg.get('message')}")

        elif mtype == "load_error":
            details = msg.get("payload") or {}
            # Keep this minimal: surface the real error details for debugging/auth handling.
            pretty = json.dumps(details, ensure_ascii=False, indent=2) if isinstance(details, dict) else str(details)
            self.set_status("WebMap failed to load (see details).")
            try:
                messagebox.showerror("Map load failed", f"The WebMap could not be loaded.\n\n{pretty}")
            except Exception:
                pass

        elif mtype == "closed":
            self.set_status("Map picker closed.")
            self.proc = None
            self.conn = None

        else:
            self.set_status(f"Unknown message: {msg}")

    def _on_close(self):
        self.close_map_picker()
        self.after(500, self.destroy)


if __name__ == "__main__":
    mp.freeze_support()
    mp.set_start_method("spawn", force=True)
    App().mainloop()