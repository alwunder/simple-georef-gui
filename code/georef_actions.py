"""Action callbacks for the Simple Georef GUI."""

import base64
import hashlib
import importlib
import json
import math
import multiprocessing as mp
import os
import queue
import re
import secrets
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image
from PIL.TiffImagePlugin import ImageFileDirectory_v2

from .georef_canvas import ZoomPanCanvas
from .georef_carter_dialog import CarterCoordinateDialog
from .georef_crs_trans import coord_transform, convert_dms_to_dd, epsg_pyproj, write_worldfile
from .georef_export import (
    EXPORT_FORMATS,
    build_feature_export_payload,
    calculate_image_extent_coords,
    export_features,
    get_layer_epsg,
    list_gdb_layer_tree,
    list_layer_fields,
    list_gpkg_layers,
    transform_payload,
)
from .georef_resources import package_resource_path, user_data_path
from .georef_tile_publish import (
    ARCGIS_ONLINE_SCALES,
    TileCacheBusyError,
    add_tile_package,
    build_web_mercator_tile_package,
    get_active_tile_cache_jobs,
    is_owned_hosted_tile_layer,
    normalize_service_name,
    publish_tile_package,
    replace_tile_layer,
    share_tile_layer,
    validate_arcgis_online_tiling_scheme,
    validate_publish_options,
    wait_for_tile_cache_idle,
)

_pymupdf_spec = importlib.util.find_spec("pymupdf")
pymupdf = importlib.import_module("pymupdf") if _pymupdf_spec else None


INPUT_EPSG_OPTIONS = [
    ("2204", "TN SPC NAD27 (US ft)"),
    ("2274", "TN SPC NAD83 (US ft)"),
    ("3857", "Web Mercator WGS84 (meters)"),
    ("4267", "NAD27 (degrees)"),
    ("4269", "NAD83 (degrees)"),
    ("4326", "WGS84 (degrees)"),
    ("26715", "NAD27 / UTM zone 15N"),
    ("26716", "NAD27 / UTM zone 16N"),
    ("26717", "NAD27 / UTM zone 17N"),
    ("26915", "NAD83 / UTM zone 15N"),
    ("26916", "NAD83 / UTM zone 16N"),
    ("26917", "NAD83 / UTM zone 17N"),
    ("32036", "TN SPC NAD27 (US ft) [DEPRECATED; USE 2204]"),
    ("32136", "TN SPC NAD83 (meters)"),
]

PORTAL_SETTINGS_FILENAME = "georef_portal_settings.json"
LEGACY_PORTAL_SETTINGS_FILENAME = "georef_map_picker_settings.json"
ARCGIS_OAUTH_SESSION_FILENAME = "georef_arcgis_oauth_session.json"
LEGACY_ARCGIS_OAUTH_SESSION_FILENAME = "arcgis_oauth_session.json"
DEFAULT_ARCGIS_OAUTH_REDIRECT_URI = "urn:ietf:wg:oauth:2.0:oob"


class TiffOptionsDialog(tk.Toplevel):
    """Modal dialog prompting for TIFF export options."""

    COMPRESSION_OPTIONS = [
        ("tiff_lzw", "Lempel-Ziv-Welch (LZW) is a widely supported lossless data compression algorithm that works by creating a dictionary of repeating patterns making it very efficient for storing images of all types."),
        ("jpeg", "Using JPEG compression on a TIFF can be useful when file size is a priority, but is lossy and may introduce artifacts. It is not recommended for high-quality archival storage of scanned documents."),
        ("packbits", "PackBits is a simple lossless compression scheme. It relies on run-length encoding (RLE) and is only effective for files that contain a large number of runs of repeated data (e.g., indexed color palettes)."),
        ("tiff_adobe_deflate", "Deflate is a lossless data compression method that combines LZ77 and Huffman coding to reduce file size. It is widely used in ZIP/GZIP and PNG files and PDF documents."),
        ("lzma", "The Lempel–Ziv–Markov (LZMA) chain algorithm uses a dictionary compression scheme to achieve a high compression ratio and an efficient, variable compression dictionary size (up to 4 GB)."),
        ("zstd", "Zstandard is a lossless compression algorithm with fast compression and decompression, striking a balance between the high compression of algorithms like LZMA/xz and the high speed of algorithms like LZ4.")
    ]

    def __init__(self, parent, has_georeferencing=False, has_projection=False):
        super().__init__(parent)
        self.title("TIFF Options")
        self.transient(parent)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.result = None

        self.compression_var = tk.StringVar(value=self.COMPRESSION_OPTIONS[0][0])
        self.quality_var = tk.StringVar(value="75")
        self.bigtiff_var = tk.BooleanVar(value=False)
        self.geotiff_header_var = tk.BooleanVar(value=False)
        self.write_worldfile_var = tk.BooleanVar(value=False)
        self.has_georeferencing = bool(has_georeferencing)
        self.has_projection = bool(has_projection)

        main = ttk.Frame(self, padding=4)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(1, weight=1)

        # Insert LabelFrame here
        comp_frame = ttk.LabelFrame(main, text="Compression")
        comp_frame.grid(row=0, column=0, sticky="ew", padx=2, pady=(0,6))

        ttk.Label(comp_frame, text="Type:").grid(row=0, column=0, sticky="w", padx=6)
        self.compression_combo = ttk.Combobox(
            comp_frame,
            textvariable=self.compression_var,
            values=[item[0] for item in self.COMPRESSION_OPTIONS],
            state="readonly",
            width=20,
        )
        self.compression_combo.grid(row=0, column=1, sticky="ew", padx=6, pady=6)
        self.compression_combo.bind("<<ComboboxSelected>>", self._on_compression_changed)

        self.description = ttk.Label(
            comp_frame,
            text=self.COMPRESSION_OPTIONS[0][1],
            wraplength=300,
            justify="left",
            width=50,
        )
        self.description.grid(row=1, column=0, columnspan=10, sticky="w", padx=6, pady=(4, 12))

        self.jpeg_label = ttk.Label(comp_frame, text="JPEG Quality (0 worst - 100 best):", foreground="#A9A9A9")
        self.jpeg_label.grid(row=2, column=0, columnspan=2, sticky="ne", padx=(0,4))
        self.quality_entry = ttk.Entry(comp_frame, width=10, textvariable=self.quality_var)
        self.quality_entry.grid(row=2, column=3, sticky="w",padx=(2, 4), pady=(0,6))
        self.quality_entry.state(["disabled"])

        self.bigtiff_check = ttk.Checkbutton(main, text="Save as BigTIFF (files larger than 4GB)", variable=self.bigtiff_var)
        self.bigtiff_check.grid(row=4, column=0, columnspan=10, sticky="w", padx=4)

        self.geotiff_header_check = ttk.Checkbutton(
            main,
            text="Embed GeoTIFF georeferencing metadata in output TIFF",
            variable=self.geotiff_header_var,
        )
        self.geotiff_header_check.grid(row=5, column=0, columnspan=10, sticky="w", padx=4)

        self.write_worldfile_check = ttk.Checkbutton(
            main,
            text="Write world file (.tfw) with TIFF output",
            variable=self.write_worldfile_var,
        )
        self.write_worldfile_check.grid(row=6, column=0, columnspan=10, sticky="w", padx=4)

        georef_help = (
            "GeoTIFF metadata and world file export require a valid georeferencing solution (at least three "
            "control points or a synthetic solution)."
        )
        if self.has_georeferencing and not self.has_projection:
            georef_help = (
                "Georeferencing is available. Set an EPSG projection to include CRS information in the GeoTIFF "
                "header."
            )
        self.georef_status_label = ttk.Label(main, text=georef_help, wraplength=310, justify="left")
        self.georef_status_label.grid(row=7, column=0, columnspan=10, sticky="w", padx=4, pady=(2, 0))

        if not self.has_georeferencing:
            self.geotiff_header_check.state(["disabled"])
            self.write_worldfile_check.state(["disabled"])
        elif not self.has_projection:
            self.geotiff_header_check.state(["disabled"])

        button_frame = ttk.Frame(main)
        button_frame.grid(row=8, column=0, columnspan=2, pady=(14, 0), sticky="e")

        ok_button = ttk.Button(button_frame, text="OK", command=self._on_ok)
        ok_button.grid(row=0, column=0, padx=(0, 6))
        cancel_button = ttk.Button(button_frame, text="Cancel", command=self._on_cancel)
        cancel_button.grid(row=0, column=1)

        self.bind("<Return>", lambda _event: self._on_ok())
        self.bind("<Escape>", lambda _event: self._on_cancel())

        self.after(10, self._center_over_parent)
        self.grab_set()
        self.compression_combo.focus_set()

    def _center_over_parent(self):
        parent = self.master
        if not parent:
            return
        self.update_idletasks()
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = parent_x + max(0, (parent_w - width) // 2)
        y = parent_y + max(0, (parent_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_compression_changed(self, _event=None):
        for comp_pair in self.COMPRESSION_OPTIONS:
            if len(comp_pair) == 2 and comp_pair[0] == self.compression_var.get():
                #print(comp_pair[1])
                comp_desc = comp_pair[1]
                self.description.config(text=comp_desc)
                break
        self._update_quality_state()

    def _update_quality_state(self):
        if self.compression_var.get() == "jpeg":
            self.quality_entry.state(["!disabled"])
            self.jpeg_label.configure(foreground="#000000")
        else:
            self.quality_entry.state(["disabled"])
            self.jpeg_label.configure(foreground="#A9A9A9")

    def _on_ok(self):
        compression = self.compression_var.get()
        quality_value = None
        if compression == "jpeg":
            try:
                quality_value = int(self.quality_var.get())
            except ValueError:
                messagebox.showerror("Invalid value", "Quality must be an integer between 0 and 100.")
                return
            if quality_value < 0 or quality_value > 100:
                messagebox.showerror("Invalid value", "Quality must be between 0 and 100.")
                return
        self.result = {
            "compression": compression,
            "quality": quality_value,
            "bigtiff": self.bigtiff_var.get(),
            "geotiff_header": self.geotiff_header_var.get(),
            "write_worldfile": self.write_worldfile_var.get(),
        }
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()

    @classmethod
    def prompt(cls, parent, has_georeferencing=False, has_projection=False):
        dialog = cls(parent, has_georeferencing=has_georeferencing, has_projection=has_projection)
        parent.wait_window(dialog)
        return dialog.result


class PublishWebTileLayerDialog(tk.Toplevel):
    """Collect metadata, cache, destination, and sharing options for a tile layer."""

    def __init__(self, parent, folders, groups, tile_layers=None, initial_options=None):
        super().__init__(parent)
        self.title("Publish Web Tile Layer")
        self.transient(parent)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.result = None
        self.folders = list(folders or [])
        self.groups = list(groups or [])
        self.tile_layers = list(tile_layers or [])

        initial_options = initial_options or {}
        self.operation_var = tk.StringVar(
            value=initial_options.get("operation_mode", "publish_new")
        )
        self.replace_target_var = tk.StringVar()
        self.archive_service_name_var = tk.StringVar(
            value=initial_options.get("archive_service_name", "")
        )
        self.replace_item_info_var = tk.BooleanVar(
            value=bool(initial_options.get("replace_item_info", False))
        )
        self.operation_note_var = tk.StringVar()
        self.title_var = tk.StringVar(value=initial_options.get("title", ""))
        self.service_name_var = tk.StringVar(value=initial_options.get("service_name", ""))
        self.tags_var = tk.StringVar(
            value=initial_options.get("tags", "georeferenced image, SimpleGeorefGUI")
        )
        self.snippet_var = tk.StringVar(value=initial_options.get("snippet", ""))
        self.folder_var = tk.StringVar()
        self.min_level_var = tk.StringVar(value=str(initial_options.get("min_level", 0)))
        self.max_level_var = tk.StringVar(value=str(initial_options.get("max_level", 19)))
        self.resampling_var = tk.StringVar(value=initial_options.get("resampling", "BILINEAR"))
        self.share_org_var = tk.BooleanVar(value=bool(initial_options.get("share_org", False)))
        self.share_everyone_var = tk.BooleanVar(value=bool(initial_options.get("share_everyone", False)))
        self.delete_source_var = tk.BooleanVar(
            value=bool(initial_options.get("delete_source_package", False))
        )
        self.delete_source_note_var = tk.StringVar(
            value="Delete the uploaded tile package after the hosted layer publishes successfully"
        )

        main = ttk.Frame(self, padding=10)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(1, weight=1)

        operation_frame = ttk.LabelFrame(main, text="Publishing mode")
        operation_frame.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 8))
        operation_frame.columnconfigure(1, weight=1)
        ttk.Radiobutton(
            operation_frame,
            text="Publish a new hosted tile layer",
            variable=self.operation_var,
            value="publish_new",
            command=self._on_operation_changed,
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=6, pady=(4, 2))
        self.replace_mode_button = ttk.Radiobutton(
            operation_frame,
            text="Replace an existing owned hosted tile layer",
            variable=self.operation_var,
            value="replace_existing",
            command=self._on_operation_changed,
        )
        self.replace_mode_button.grid(
            row=1, column=0, columnspan=2, sticky="w", padx=6, pady=2
        )
        ttk.Label(operation_frame, text="Target layer:").grid(
            row=2, column=0, sticky="e", padx=(18, 6), pady=2
        )
        target_labels = [layer["label"] for layer in self.tile_layers]
        self.replace_target_combo = ttk.Combobox(
            operation_frame,
            textvariable=self.replace_target_var,
            values=target_labels,
            state="readonly",
            width=54,
        )
        self.replace_target_combo.grid(row=2, column=1, sticky="ew", padx=(0, 6), pady=2)
        self.replace_target_combo.bind(
            "<<ComboboxSelected>>",
            lambda _event: self._on_target_changed(),
        )
        initial_target_id = str(initial_options.get("replace_target_id") or "")
        initial_target_label = next(
            (
                layer["label"]
                for layer in self.tile_layers
                if layer["id"] == initial_target_id
            ),
            target_labels[0] if target_labels else "",
        )
        self.replace_target_var.set(initial_target_label)

        ttk.Label(operation_frame, text="Temporary archive service:").grid(
            row=3, column=0, sticky="e", padx=(18, 6), pady=2
        )
        self.archive_service_entry = ttk.Entry(
            operation_frame,
            textvariable=self.archive_service_name_var,
            width=54,
        )
        self.archive_service_entry.grid(row=3, column=1, sticky="ew", padx=(0, 6), pady=2)
        self.replace_item_info_button = ttk.Checkbutton(
            operation_frame,
            text="Replace the target's title, summary, description, tags, and thumbnail",
            variable=self.replace_item_info_var,
        )
        self.replace_item_info_button.grid(
            row=4, column=1, sticky="w", padx=(0, 6), pady=2
        )
        ttk.Label(
            operation_frame,
            textvariable=self.operation_note_var,
            wraplength=535,
            justify="left",
        ).grid(row=5, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 5))

        ttk.Label(main, text="Layer title:").grid(row=1, column=0, sticky="e", padx=(0, 6), pady=3)
        title_entry = ttk.Entry(main, textvariable=self.title_var, width=58)
        title_entry.grid(row=1, column=1, columnspan=3, sticky="ew", pady=3)

        ttk.Label(main, text="Service name:").grid(row=2, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(main, textvariable=self.service_name_var, width=58).grid(
            row=2, column=1, columnspan=3, sticky="ew", pady=3
        )
        ttk.Label(
            main,
            text="Letters, numbers, and underscores only; the name must be unique in the organization.",
            wraplength=450,
            justify="left",
        ).grid(row=3, column=1, columnspan=3, sticky="w")

        ttk.Label(main, text="Summary:").grid(row=4, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(main, textvariable=self.snippet_var, width=58).grid(
            row=4, column=1, columnspan=3, sticky="ew", pady=3
        )

        ttk.Label(main, text="Tags:").grid(row=5, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(main, textvariable=self.tags_var, width=58).grid(
            row=5, column=1, columnspan=3, sticky="ew", pady=3
        )

        ttk.Label(main, text="Description:").grid(row=6, column=0, sticky="ne", padx=(0, 6), pady=3)
        self.description_text = tk.Text(main, width=58, height=4, wrap="word")
        self.description_text.grid(row=6, column=1, columnspan=3, sticky="ew", pady=3)
        self.description_text.insert("1.0", initial_options.get("description", ""))

        ttk.Separator(main, orient="horizontal").grid(
            row=7, column=0, columnspan=4, sticky="ew", pady=8
        )

        ttk.Label(main, text="My Content folder:").grid(
            row=8, column=0, sticky="e", padx=(0, 6), pady=3
        )
        folder_labels = [folder["label"] for folder in self.folders]
        folder_combo = ttk.Combobox(
            main,
            textvariable=self.folder_var,
            values=folder_labels,
            state="readonly",
            width=40,
        )
        folder_combo.grid(row=8, column=1, columnspan=3, sticky="ew", pady=3)
        initial_folder_id = str(initial_options.get("folder_id") or "")
        initial_folder_label = next(
            (folder["label"] for folder in self.folders if folder["id"] == initial_folder_id),
            folder_labels[0] if folder_labels else "",
        )
        self.folder_var.set(initial_folder_label)

        ttk.Label(main, text="Cache levels:").grid(row=9, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Label(main, text="Minimum").grid(row=9, column=1, sticky="w")
        ttk.Spinbox(
            main,
            from_=0,
            to=len(ARCGIS_ONLINE_SCALES) - 1,
            textvariable=self.min_level_var,
            width=5,
        ).grid(row=9, column=1, sticky="e", padx=(0, 6))
        ttk.Label(main, text="Maximum").grid(row=9, column=2, sticky="e", padx=(10, 4))
        ttk.Spinbox(
            main,
            from_=0,
            to=len(ARCGIS_ONLINE_SCALES) - 1,
            textvariable=self.max_level_var,
            width=5,
        ).grid(row=9, column=3, sticky="w")
        ttk.Label(
            main,
            text="Higher maximum levels create larger packages and take longer to build and upload.",
            wraplength=450,
            justify="left",
        ).grid(row=10, column=1, columnspan=3, sticky="w")

        ttk.Label(main, text="Resampling:").grid(row=11, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Combobox(
            main,
            textvariable=self.resampling_var,
            values=("NEAREST", "BILINEAR", "CUBIC"),
            state="readonly",
            width=14,
        ).grid(row=11, column=1, sticky="w", pady=3)

        sharing_frame = ttk.LabelFrame(main, text="Sharing")
        sharing_frame.grid(row=12, column=0, columnspan=4, sticky="ew", pady=(8, 4))
        self.share_org_button = ttk.Checkbutton(
            sharing_frame,
            text="Share with my organization",
            variable=self.share_org_var,
        )
        self.share_org_button.grid(row=0, column=0, sticky="w", padx=6, pady=3)
        self.share_everyone_button = ttk.Checkbutton(
            sharing_frame,
            text="Share with everyone (public)",
            variable=self.share_everyone_var,
        )
        self.share_everyone_button.grid(row=1, column=0, sticky="w", padx=6, pady=3)

        self.group_label = ttk.Label(sharing_frame, text="Share with groups:")
        self.group_label.grid(
            row=0, column=1, sticky="nw", padx=(18, 6), pady=3
        )
        self.group_listbox = tk.Listbox(
            sharing_frame,
            selectmode="extended",
            exportselection=False,
            width=38,
            height=min(5, max(2, len(self.groups))),
        )
        self.group_listbox.grid(row=0, column=2, rowspan=3, sticky="ew", padx=(0, 6), pady=3)
        selected_group_ids = set(initial_options.get("group_ids") or [])
        for index, group in enumerate(self.groups):
            self.group_listbox.insert("end", group["label"])
            if group["id"] in selected_group_ids:
                self.group_listbox.selection_set(index)

        self.delete_source_button = ttk.Checkbutton(
            main,
            textvariable=self.delete_source_note_var,
            variable=self.delete_source_var,
        )
        self.delete_source_button.grid(
            row=13,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(6, 0),
        )
        ttk.Label(
            main,
            text=(
                "The image is reprojected to EPSG:3857 and cached locally with the fixed "
                "ArcGIS Online / Bing Maps / Google Maps tiling scheme before upload. "
                "High cache levels and ArcGIS Online storage may consume substantial time, disk space, and credits."
            ),
            wraplength=560,
            justify="left",
        ).grid(row=14, column=0, columnspan=4, sticky="w", pady=(8, 0))

        buttons = ttk.Frame(main)
        buttons.grid(row=15, column=0, columnspan=4, sticky="e", pady=(12, 0))
        self.publish_button = ttk.Button(buttons, text="Publish", command=self._on_ok)
        self.publish_button.grid(row=0, column=0, padx=(0, 6))
        ttk.Button(buttons, text="Cancel", command=self._on_cancel).grid(row=0, column=1)

        if not self.tile_layers:
            self.replace_mode_button.state(["disabled"])
            self.operation_var.set("publish_new")
        self._on_operation_changed(update_names=False)
        self.bind("<Escape>", lambda _event: self._on_cancel())
        self.after(10, self._center_over_parent)
        self.grab_set()
        title_entry.focus_set()

    def _selected_target(self):
        target_label = self.replace_target_var.get()
        return next(
            (layer for layer in self.tile_layers if layer["label"] == target_label),
            None,
        )

    def _on_target_changed(self):
        target = self._selected_target()
        if target is None:
            return
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        service_stem = target.get("service_name") or target.get("title") or "tile_layer"
        self.service_name_var.set(
            normalize_service_name(f"{service_stem}_update_{timestamp}")
        )
        self.archive_service_name_var.set(
            normalize_service_name(f"{service_stem}_archive_{timestamp}")
        )

    def _on_operation_changed(self, update_names=True):
        replacing = self.operation_var.get() == "replace_existing"
        target_state = "readonly" if replacing and self.tile_layers else "disabled"
        self.replace_target_combo.configure(state=target_state)
        self.archive_service_entry.configure(state="normal" if replacing else "disabled")
        if replacing:
            self.replace_item_info_button.state(["!disabled"])
            self.share_org_button.state(["disabled"])
            self.share_everyone_button.state(["disabled"])
            self.group_listbox.configure(state="disabled")
            self.group_label.state(["disabled"])
            self.delete_source_button.state(["disabled"])
            self.delete_source_note_var.set(
                "Replacement moves the temporary archive and uploaded tile package "
                "to the recycle bin after success"
            )
            self.publish_button.configure(text="Publish and Replace")
            self.operation_note_var.set(
                "The target keeps its item ID, URL, and sharing. The temporary archive "
                "and uploaded package are moved to the recycle bin after success."
            )
            if update_names:
                self._on_target_changed()
        else:
            self.replace_item_info_button.state(["disabled"])
            self.share_org_button.state(["!disabled"])
            self.share_everyone_button.state(["!disabled"])
            self.group_listbox.configure(state="normal")
            self.group_label.state(["!disabled"])
            self.delete_source_button.state(["!disabled"])
            self.delete_source_note_var.set(
                "Delete the uploaded tile package after the hosted layer publishes successfully"
            )
            self.publish_button.configure(text="Publish")
            if self.tile_layers:
                self.operation_note_var.set(
                    "Choose replacement mode to update an owned hosted raster tile layer "
                    "without changing its production item ID or URL."
                )
            else:
                self.operation_note_var.set(
                    "No owned hosted raster tile layers were found for replacement."
                )

    def _center_over_parent(self):
        self.update_idletasks()
        parent = self.master
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_ok(self):
        folder_label = self.folder_var.get()
        folder_id = next(
            (folder["id"] for folder in self.folders if folder["label"] == folder_label),
            "",
        )
        group_ids = [self.groups[index]["id"] for index in self.group_listbox.curselection()]
        target = self._selected_target()
        try:
            self.result = validate_publish_options(
                {
                    "title": self.title_var.get(),
                    "service_name": self.service_name_var.get(),
                    "snippet": self.snippet_var.get(),
                    "tags": self.tags_var.get(),
                    "description": self.description_text.get("1.0", "end").strip(),
                    "folder_id": folder_id,
                    "min_level": self.min_level_var.get(),
                    "max_level": self.max_level_var.get(),
                    "resampling": self.resampling_var.get(),
                    "share_org": self.share_org_var.get(),
                    "share_everyone": self.share_everyone_var.get(),
                    "group_ids": group_ids,
                    "delete_source_package": self.delete_source_var.get(),
                    "operation_mode": self.operation_var.get(),
                    "replace_target_id": target["id"] if target else "",
                    "replace_target_title": target["title"] if target else "",
                    "archive_service_name": self.archive_service_name_var.get(),
                    "replace_item_info": self.replace_item_info_var.get(),
                }
            )
        except ValueError as exc:
            messagebox.showerror("Publish Web Tile Layer", str(exc), parent=self)
            return
        if self.result["operation_mode"] == "replace_existing":
            confirmed = messagebox.askyesno(
                "Confirm Tile Layer Replacement",
                (
                    f"Replace '{self.result['replace_target_title']}' after the corrected "
                    "update layer publishes?\n\n"
                    f"Production item: {self.result['replace_target_id']}\n"
                    f"Temporary archive service: {self.result['archive_service_name']}\n\n"
                    "The production item ID, URL, and sharing will remain unchanged. "
                    "The temporary archive layer and uploaded tile package will be "
                    "moved to the recycle bin after the replacement succeeds."
                ),
                parent=self,
            )
            if not confirmed:
                self.result = None
                return
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()

    @classmethod
    def prompt(cls, parent, folders, groups, tile_layers=None, initial_options=None):
        dialog = cls(
            parent,
            folders,
            groups,
            tile_layers=tile_layers,
            initial_options=initial_options,
        )
        parent.wait_window(dialog)
        return dialog.result


class ExportVectorFeaturesDialog(tk.Toplevel):
    """Dialog for selecting export vector feature options."""

    AGOL_FORMAT_LABEL = "ArcGIS Online Hosted Feature Layer"

    def __init__(self, parent, has_custom_aoi=False, initial_options=None):
        super().__init__(parent)
        self.title("Export Vector Features")
        self.transient(parent)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.result = None
        self.has_custom_aoi = bool(has_custom_aoi)

        initial_options = initial_options or {}
        initial_format = initial_options.get("format", EXPORT_FORMATS[0])
        if initial_format not in EXPORT_FORMATS:
            initial_format = EXPORT_FORMATS[0]
        initial_custom_aoi = bool(initial_options.get("include_custom_aoi", has_custom_aoi))
        initial_image_extent = bool(initial_options.get("include_image_extent", True))

        self.format_var = tk.StringVar(value=initial_format)
        self.custom_aoi_var = tk.BooleanVar(value=initial_custom_aoi)
        self.image_extent_var = tk.BooleanVar(value=initial_image_extent)
        initial_mode = initial_options.get("operation_mode", "append")
        if initial_mode not in {"new", "append", "replace"}:
            initial_mode = "append"
        self.operation_mode_var = tk.StringVar(value=initial_mode)

        self.format_radio_buttons = {}

        main = ttk.Frame(self, padding=8)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)

        format_frame = ttk.LabelFrame(main, text="Export Format")
        format_frame.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        for idx, option in enumerate(EXPORT_FORMATS):
            radio_button = ttk.Radiobutton(
                format_frame,
                text=option,
                value=option,
                variable=self.format_var,
            )
            radio_button.grid(row=idx, column=0, sticky="w", padx=6, pady=2)
            self.format_radio_buttons[option] = radio_button

        options_frame = ttk.LabelFrame(main, text="AOI Options")
        options_frame.grid(row=3, column=0, sticky="ew")
        self.custom_aoi_check = ttk.Checkbutton(
            options_frame,
            text="Export custom AOI",
            variable=self.custom_aoi_var,
            command=self._sync_operation_constraints,
        )
        self.custom_aoi_check.grid(row=0, column=0, sticky="w", padx=6, pady=2)
        if not self.has_custom_aoi:
            self.custom_aoi_check.state(["disabled"])
            self.custom_aoi_var.set(False)

        self.image_extent_check = ttk.Checkbutton(
            options_frame,
            text="Export image extent as AOI",
            variable=self.image_extent_var,
            command=self._sync_operation_constraints,
        )
        self.image_extent_check.grid(row=1, column=0, sticky="w", padx=6, pady=2)

        mode_frame = ttk.LabelFrame(main, text="Operation")
        mode_frame.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        self.new_mode_radio = ttk.Radiobutton(mode_frame, text="New", value="new", variable=self.operation_mode_var)
        self.new_mode_radio.grid(row=0, column=0, sticky="w", padx=6, pady=2)
        self.append_mode_radio = ttk.Radiobutton(mode_frame, text="Append", value="append", variable=self.operation_mode_var)
        self.append_mode_radio.grid(row=0, column=1, sticky="w", padx=6, pady=2)
        self.replace_mode_radio = ttk.Radiobutton(mode_frame, text="Replace", value="replace", variable=self.operation_mode_var)
        self.replace_mode_radio.grid(row=0, column=2, sticky="w", padx=6, pady=2)

        button_frame = ttk.Frame(main)
        button_frame.grid(row=5, column=0, sticky="e", pady=(12, 0))
        ttk.Button(button_frame, text="OK", command=self._on_ok).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(button_frame, text="Cancel", command=self._on_cancel).grid(row=0, column=1)

        self.format_var.trace_add("write", self._on_format_or_mode_changed)
        self.operation_mode_var.trace_add("write", self._on_format_or_mode_changed)
        self.custom_aoi_var.trace_add("write", self._on_aoi_selection_changed)
        self.image_extent_var.trace_add("write", self._on_aoi_selection_changed)

        self.bind("<Return>", lambda _event: self._on_ok())
        self.bind("<Escape>", lambda _event: self._on_cancel())

        self.after(10, self._center_over_parent)
        self.after(20, self._sync_operation_constraints)
        self.grab_set()

    def _center_over_parent(self):
        parent = self.master
        if not parent:
            return
        self.update_idletasks()
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = parent_x + max(0, (parent_w - width) // 2)
        y = parent_y + max(0, (parent_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_format_or_mode_changed(self, *_args):
        self._sync_operation_constraints()

    def _on_aoi_selection_changed(self, *_args):
        self._sync_operation_constraints()

    def _sync_operation_constraints(self):
        selected_mode = self.operation_mode_var.get()
        selected_format = self.format_var.get()
        both_aoi_selected = self.custom_aoi_var.get() and self.image_extent_var.get()

        agol_radio = self.format_radio_buttons.get(self.AGOL_FORMAT_LABEL)
        if agol_radio is not None:
            if selected_mode == "new":
                agol_radio.state(["disabled"])
                if selected_format == self.AGOL_FORMAT_LABEL:
                    self.format_var.set(EXPORT_FORMATS[0])
            else:
                agol_radio.state(["!disabled"])

        if selected_format == self.AGOL_FORMAT_LABEL:
            self.new_mode_radio.state(["disabled"])
            if selected_mode == "new":
                self.operation_mode_var.set("append")
        else:
            self.new_mode_radio.state(["!disabled"])

        self.replace_mode_radio.state(["!disabled"])

        current_mode = self.operation_mode_var.get()
        if current_mode == "replace":
            if both_aoi_selected:
                self.custom_aoi_var.set(False)
                self.image_extent_var.set(False)
            self.image_extent_check.state(["!disabled"])
            if self.has_custom_aoi:
                self.custom_aoi_check.state(["!disabled"])
        else:
            if self.has_custom_aoi:
                self.custom_aoi_check.state(["!disabled"])
            self.image_extent_check.state(["!disabled"])

    def _on_ok(self):
        self.result = {
            "format": self.format_var.get(),
            "include_custom_aoi": self.custom_aoi_var.get(),
            "include_image_extent": self.image_extent_var.get(),
            "operation_mode": self.operation_mode_var.get(),
        }
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()

    @classmethod
    def prompt(cls, parent, has_custom_aoi=False, initial_options=None):
        dialog = cls(parent, has_custom_aoi=has_custom_aoi, initial_options=initial_options)
        parent.wait_window(dialog)
        return dialog.result


class AppendFieldMappingDialog(tk.Toplevel):
    """Dialog for mapping source attributes to editable target fields during append."""

    IGNORE_VALUE = "-- ignore --"
    DEFAULT_ATTRIBUTE_NAMES = ("image_name",)

    def __init__(
        self,
        parent,
        target_fields,
        parsed_attributes,
        locked_field_assignments=None,
        load_schema_callback=None,
    ):
        super().__init__(parent)
        self.title("Append Field Mapping")
        self.transient(parent)
        self.resizable(True, True)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.result = None

        self.target_fields = list(target_fields or [])
        self.locked_field_assignments = dict(locked_field_assignments or {})
        self.parsed_attributes = self._merge_with_default_attributes(parsed_attributes)
        self.attribute_names = [self.IGNORE_VALUE] + list(self.parsed_attributes.keys())
        self.load_schema_callback = load_schema_callback
        self.mapping_vars = {}
        self.preview_value_vars = {}
        self.mapping_comboboxes = {}

        main = ttk.Frame(self, padding=8)
        main.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        main.columnconfigure(0, weight=1)

        top_frame = ttk.Frame(main)
        top_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        top_frame.columnconfigure(0, weight=1)

        ttk.Label(
            top_frame,
            text="Enter attributes into target fields or map via file name schema",
        ).grid(row=0, column=0, sticky="w")

        button_strip = ttk.Frame(top_frame)
        button_strip.grid(row=0, column=1, sticky="e")
        ttk.Button(button_strip, text="Load File Name Schema", command=self._load_name_schema).grid(
            row=0,
            column=0,
            padx=(0, 4),
        )
        ttk.Button(button_strip, text="Auto Match", command=self._auto_match).grid(row=0, column=1, padx=(0, 4))
        ttk.Button(button_strip, text="Clear", command=self._clear_matches).grid(row=0, column=2, padx=(0, 4))

        paned_window = ttk.Panedwindow(main, orient="horizontal")
        paned_window.grid(row=1, column=0, sticky="nsew")

        left_container = ttk.Frame(paned_window)
        paned_window.add(left_container, weight=4)
        left_container.rowconfigure(1, weight=1)
        left_container.columnconfigure(0, weight=1)

        header = ttk.Frame(left_container)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        ttk.Label(header, text="Target Field", width=24, anchor="w").grid(row=0, column=0, sticky="w", padx=4)
        ttk.Label(header, text="Target Type", width=18, anchor="w").grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(header, text="Parsed Attribute", width=24, anchor="w").grid(row=0, column=2, sticky="w", padx=4)
        ttk.Label(header, text="Field Value", width=32, anchor="w").grid(row=0, column=3, sticky="w", padx=4)

        rows_container = ttk.Frame(left_container)
        rows_container.grid(row=1, column=0, sticky="nsew")
        rows_container.rowconfigure(0, weight=1)
        rows_container.columnconfigure(0, weight=1)

        rows_canvas = tk.Canvas(rows_container, highlightthickness=0, borderwidth=0, height=360)
        rows_canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(rows_container, orient="vertical", command=rows_canvas.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        rows_canvas.configure(yscrollcommand=scrollbar.set)

        self.scrollable_rows_frame = ttk.Frame(rows_canvas)
        self._canvas_window = rows_canvas.create_window((0, 0), window=self.scrollable_rows_frame, anchor="nw")

        def _on_rows_configured(_event):
            rows_canvas.configure(scrollregion=rows_canvas.bbox("all"))

        def _on_canvas_resized(event):
            rows_canvas.itemconfigure(self._canvas_window, width=event.width)

        self.scrollable_rows_frame.bind("<Configure>", _on_rows_configured)
        rows_canvas.bind("<Configure>", _on_canvas_resized)

        for row_index, target_field in enumerate(self.target_fields):
            self._add_mapping_row(row_index, target_field)

        right_container = ttk.Frame(paned_window, padding=(8, 4, 0, 0))
        paned_window.add(right_container, weight=1)
        right_container.rowconfigure(1, weight=1)
        right_container.columnconfigure(0, weight=1)

        ttk.Label(right_container, text="Parsed Attributes").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.reference_tree = ttk.Treeview(right_container, columns=("value",), show="headings", height=14)
        self.reference_tree.heading("value", text="Name = Value")
        self.reference_tree.column("value", width=290, anchor="w")
        self.reference_tree.grid(row=1, column=0, sticky="nsew")
        reference_scrollbar = ttk.Scrollbar(right_container, orient="vertical", command=self.reference_tree.yview)
        reference_scrollbar.grid(row=1, column=1, sticky="ns")
        reference_x_scrollbar = ttk.Scrollbar(right_container, orient="horizontal", command=self.reference_tree.xview)
        reference_x_scrollbar.grid(row=2, column=0, sticky="ew")
        self.reference_tree.configure(yscrollcommand=reference_scrollbar.set)
        self.reference_tree.configure(xscrollcommand=reference_x_scrollbar.set)
        self._refresh_reference_tree()

        bottom_frame = ttk.Frame(main)
        bottom_frame.grid(row=2, column=0, sticky="e", pady=(8, 0))
        ttk.Button(bottom_frame, text="OK", command=self._on_ok).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(bottom_frame, text="Cancel", command=self._on_cancel).grid(row=0, column=1)

        self._auto_match()

        self.bind("<Return>", lambda _event: self._on_ok())
        self.bind("<Escape>", lambda _event: self._on_cancel())

        self.after(10, self._center_over_parent)
        self.grab_set()

    def _add_mapping_row(self, row_index, target_field):
        target_field_name = str(target_field.get("name", "")).strip()
        target_field_type = str(target_field.get("type", "")).strip()

        row_frame = ttk.Frame(self.scrollable_rows_frame, padding=(2, 2))
        row_frame.grid(row=row_index, column=0, sticky="ew")

        ttk.Label(row_frame, text=target_field_name, width=24, anchor="w").grid(row=0, column=0, sticky="w", padx=4)
        ttk.Label(row_frame, text=target_field_type, width=18, anchor="w").grid(row=0, column=1, sticky="w", padx=4)

        mapping_var = tk.StringVar(value=self.IGNORE_VALUE)
        self.mapping_vars[target_field_name] = mapping_var

        lock_config = self.locked_field_assignments.get(target_field_name) or self.locked_field_assignments.get(
            target_field_name.lower()
        )
        combobox_values = self.attribute_names
        combobox_state = "readonly"
        if lock_config:
            display_label = str(lock_config.get("display_label", "")).strip()
            if not display_label:
                display_label = self.IGNORE_VALUE
            combobox_values = [display_label]
            mapping_var.set(display_label)
            combobox_state = "disabled"

        combobox = ttk.Combobox(
            row_frame,
            textvariable=mapping_var,
            values=combobox_values,
            state=combobox_state,
            width=28,
        )
        combobox.grid(row=0, column=2, sticky="w", padx=4)
        self.mapping_comboboxes[target_field_name] = combobox
        if combobox_state != "disabled":
            combobox.bind("<<ComboboxSelected>>", lambda _event, field_name=target_field_name: self._update_preview(field_name))

        preview_value_var = tk.StringVar(value="")
        preview_entry = ttk.Entry(row_frame, textvariable=preview_value_var, width=34)
        preview_entry.grid(row=0, column=3, sticky="w", padx=4)
        if combobox_state == "disabled":
            preview_entry.state(["disabled"])
        self.preview_value_vars[target_field_name] = preview_value_var
        self._update_preview(target_field_name)

    def _resolve_locked_attribute_value(self, attribute_name):
        lock_config = self.locked_field_assignments.get(attribute_name) or self.locked_field_assignments.get(
            str(attribute_name).lower()
        )
        if not isinstance(lock_config, dict):
            return None
        preview_value = lock_config.get("preview_value")
        if preview_value is not None and str(preview_value).strip() != "":
            return preview_value
        display_label = lock_config.get("display_label")
        if display_label is not None and str(display_label).strip() not in {"", self.IGNORE_VALUE}:
            return display_label
        return None

    def _merge_with_default_attributes(self, parsed_attributes):
        merged_attributes = {}
        if isinstance(parsed_attributes, dict):
            merged_attributes.update(parsed_attributes)

        previous_attributes = getattr(self, "parsed_attributes", {})
        for default_attribute_name in self.DEFAULT_ATTRIBUTE_NAMES:
            default_value = merged_attributes.get(default_attribute_name)
            if default_value is None or str(default_value).strip() == "":
                previous_value = previous_attributes.get(default_attribute_name)
                if previous_value is not None and str(previous_value).strip() != "":
                    default_value = previous_value
            if default_value is None:
                default_value = ""
            merged_attributes[default_attribute_name] = default_value

        locked_aoi_value = self._resolve_locked_attribute_value("aoi_type")
        current_aoi_value = merged_attributes.get("aoi_type")
        if locked_aoi_value is not None:
            merged_attributes["aoi_type"] = locked_aoi_value
        elif current_aoi_value is None or str(current_aoi_value).strip() == "":
            previous_aoi_value = previous_attributes.get("aoi_type")
            if previous_aoi_value is not None and str(previous_aoi_value).strip() != "":
                merged_attributes["aoi_type"] = previous_aoi_value
            else:
                merged_attributes.pop("aoi_type", None)

        return merged_attributes

    def _refresh_reference_tree(self):
        if not hasattr(self, "reference_tree"):
            return
        self.reference_tree.delete(*self.reference_tree.get_children())
        for attribute_name, attribute_value in self.parsed_attributes.items():
            self.reference_tree.insert("", "end", values=(f"{attribute_name} = {attribute_value}",))

    def _refresh_attribute_names(self):
        self.parsed_attributes = self._merge_with_default_attributes(self.parsed_attributes)
        self.attribute_names = [self.IGNORE_VALUE] + list(self.parsed_attributes.keys())
        for target_field_name, combobox in self.mapping_comboboxes.items():
            lock_config = self.locked_field_assignments.get(target_field_name) or self.locked_field_assignments.get(
                target_field_name.lower()
            )
            if lock_config:
                continue
            mapping_var = self.mapping_vars.get(target_field_name)
            current_value = mapping_var.get() if mapping_var else self.IGNORE_VALUE
            updated_values = list(self.attribute_names)
            if current_value not in updated_values:
                current_value = self.IGNORE_VALUE
                mapping_var.set(self.IGNORE_VALUE)
            combobox.configure(values=updated_values)
            if current_value != self.IGNORE_VALUE:
                self._update_preview(target_field_name)

    def _load_name_schema(self):
        if not callable(self.load_schema_callback):
            return
        parsed_attributes = self.load_schema_callback()
        if not isinstance(parsed_attributes, dict) or not parsed_attributes:
            return
        self.parsed_attributes = self._merge_with_default_attributes(parsed_attributes)
        self._refresh_attribute_names()
        self._refresh_reference_tree()
        self._auto_match()

    def _center_over_parent(self):
        parent = self.master
        if not parent:
            return
        self.update_idletasks()
        width = min(max(980, self.winfo_reqwidth()), 1280)
        height = min(max(520, self.winfo_reqheight()), 820)
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        x_position = parent_x + max(0, (parent_w - width) // 2)
        y_position = parent_y + max(0, (parent_h - height) // 2)
        self.geometry(f"{width}x{height}+{x_position}+{y_position}")

    def _normalize_name(self, field_name):
        return str(field_name).lower().replace("_", "").replace(" ", "")

    def _auto_match(self):
        normalized_lookup = {
            self._normalize_name(attribute_name): attribute_name
            for attribute_name in self.parsed_attributes.keys()
        }
        for target_field in self.target_fields:
            target_field_name = str(target_field.get("name", "")).strip()
            if target_field_name in self.locked_field_assignments or target_field_name.lower() in self.locked_field_assignments:
                self._update_preview(target_field_name)
                continue
            normalized_target_name = self._normalize_name(target_field_name)
            selected_attribute_name = normalized_lookup.get(normalized_target_name, self.IGNORE_VALUE)
            self.mapping_vars[target_field_name].set(selected_attribute_name)
            self._update_preview(target_field_name)

    def _clear_matches(self):
        for target_field_name, mapping_var in self.mapping_vars.items():
            if target_field_name in self.locked_field_assignments or target_field_name.lower() in self.locked_field_assignments:
                self._update_preview(target_field_name)
                continue
            mapping_var.set(self.IGNORE_VALUE)
            self._update_preview(target_field_name)

    def _update_preview(self, target_field_name):
        selected_attribute_name = self.mapping_vars[target_field_name].get()
        preview_value_var = self.preview_value_vars.get(target_field_name)
        if preview_value_var is None:
            return
        if selected_attribute_name == self.IGNORE_VALUE:
            preview_value_var.set("")
            return
        lock_config = self.locked_field_assignments.get(target_field_name) or self.locked_field_assignments.get(
            target_field_name.lower()
        )
        if lock_config and "preview_value" in lock_config:
            preview_value = lock_config.get("preview_value")
            preview_value_var.set("" if preview_value is None else str(preview_value))
            return
        preview_value = self.parsed_attributes.get(selected_attribute_name)
        preview_value_var.set("" if preview_value is None else str(preview_value))

    def _collect_mapping(self):
        mapping = {}
        field_values = {}
        for target_field_name, mapping_var in self.mapping_vars.items():
            if target_field_name in self.locked_field_assignments or target_field_name.lower() in self.locked_field_assignments:
                continue
            selected_attribute_name = mapping_var.get().strip()
            if (
                selected_attribute_name
                and selected_attribute_name != self.IGNORE_VALUE
                and selected_attribute_name in self.parsed_attributes
            ):
                mapping[target_field_name] = selected_attribute_name

            preview_value_var = self.preview_value_vars.get(target_field_name)
            preview_value_text = ""
            if preview_value_var is not None:
                preview_value_text = preview_value_var.get().strip()
            if preview_value_text:
                field_values[target_field_name] = preview_value_text

        return mapping, field_values

    def _on_ok(self):
        mapping, field_values = self._collect_mapping()
        if not mapping and not field_values:
            proceed_without_mapping = messagebox.askyesno(
                "Append Field Mapping",
                "No target fields have mapped or entered values. Continue with system/default attributes only?",
            )
            if not proceed_without_mapping:
                return
        self.result = {
            "mapping": mapping,
            "field_values": field_values,
            "parsed_attributes": dict(self.parsed_attributes),
        }
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()

    @classmethod
    def prompt(
        cls,
        parent,
        target_fields,
        parsed_attributes,
        locked_field_assignments=None,
        load_schema_callback=None,
    ):
        dialog = cls(
            parent,
            target_fields=target_fields,
            parsed_attributes=parsed_attributes,
            locked_field_assignments=locked_field_assignments,
            load_schema_callback=load_schema_callback,
        )
        parent.wait_window(dialog)
        return dialog.result


class ReplaceGeometryMatchDialog(tk.Toplevel):
    """Dialog for selecting target/source fields used to locate replacement geometry rows."""

    def __init__(self, parent, target_fields, source_fields, source_values, initial_target_field=None, initial_source_field=None):
        super().__init__(parent)
        self.title("Replace Geometry Match")
        self.transient(parent)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.result = None

        self.target_field_var = tk.StringVar()
        self.source_field_var = tk.StringVar()
        self.match_value_var = tk.StringVar()
        self.source_values = source_values or {}

        target_field_list = list(target_fields or [])
        source_field_list = list(source_fields or [])

        main = ttk.Frame(self, padding=8)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(1, weight=1)

        ttk.Label(main, text="Target field:").grid(row=0, column=0, sticky="w", padx=(0, 6), pady=(0, 6))
        self.target_field_combo = ttk.Combobox(
            main,
            textvariable=self.target_field_var,
            values=target_field_list,
            state="readonly",
            width=42,
        )
        self.target_field_combo.grid(row=0, column=1, sticky="ew", pady=(0, 6))

        ttk.Label(main, text="Source field:").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=(0, 6))
        self.source_field_combo = ttk.Combobox(
            main,
            textvariable=self.source_field_var,
            values=source_field_list,
            state="readonly" if source_field_list else "disabled",
            width=42,
        )
        self.source_field_combo.grid(row=1, column=1, sticky="ew", pady=(0, 6))
        self.source_field_combo.bind("<<ComboboxSelected>>", self._on_source_field_selected)

        ttk.Label(main, text="Match value:").grid(row=2, column=0, sticky="w", padx=(0, 6))
        self.match_value_entry = ttk.Entry(main, textvariable=self.match_value_var, width=44)
        self.match_value_entry.grid(row=2, column=1, sticky="ew")

        info_text = (
            "Choose a destination field and source field to find an existing feature row. "
            "If no source schema is loaded, enter the exact match value manually."
        )
        ttk.Label(main, text=info_text, wraplength=480, justify="left").grid(
            row=3,
            column=0,
            columnspan=2,
            sticky="w",
            pady=(8, 0),
        )

        button_frame = ttk.Frame(main)
        button_frame.grid(row=4, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(button_frame, text="OK", command=self._on_ok).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(button_frame, text="Cancel", command=self._on_cancel).grid(row=0, column=1)

        if target_field_list:
            if initial_target_field in target_field_list:
                self.target_field_var.set(initial_target_field)
            else:
                self.target_field_var.set(target_field_list[0])
        if source_field_list:
            if initial_source_field in source_field_list:
                self.source_field_var.set(initial_source_field)
            else:
                self.source_field_var.set(source_field_list[0])
            self._on_source_field_selected()

        self.bind("<Return>", lambda _event: self._on_ok())
        self.bind("<Escape>", lambda _event: self._on_cancel())

        self.after(10, self._center_over_parent)
        self.grab_set()

    def _center_over_parent(self):
        parent = self.master
        if not parent:
            return
        self.update_idletasks()
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = parent_x + max(0, (parent_w - width) // 2)
        y = parent_y + max(0, (parent_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_source_field_selected(self, _event=None):
        source_field_name = self.source_field_var.get().strip()
        if not source_field_name:
            return
        field_value = self.source_values.get(source_field_name)
        if field_value is None:
            self.match_value_var.set("")
        else:
            self.match_value_var.set(str(field_value))

    def _on_ok(self):
        target_field_name = self.target_field_var.get().strip()
        source_field_name = self.source_field_var.get().strip()
        match_value = self.match_value_var.get().strip()
        if not target_field_name:
            messagebox.showerror("Replace Geometry", "Select a target field.")
            return
        if not match_value:
            messagebox.showerror("Replace Geometry", "Provide a match value.")
            return
        self.result = {
            "target_field": target_field_name,
            "source_field": source_field_name,
            "match_value": match_value,
        }
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()

    @classmethod
    def prompt(
        cls,
        parent,
        target_fields,
        source_fields,
        source_values,
        initial_target_field=None,
        initial_source_field=None,
    ):
        dialog = cls(
            parent,
            target_fields=target_fields,
            source_fields=source_fields,
            source_values=source_values,
            initial_target_field=initial_target_field,
            initial_source_field=initial_source_field,
        )
        parent.wait_window(dialog)
        return dialog.result


class LayerSelectionDialog(tk.Toplevel):
    """Dialog to select or create a layer within a dataset."""

    def __init__(self, parent, dataset_label, tree_data=None, flat_layers=None):
        super().__init__(parent)
        self.title("Select Target Layer")
        self.transient(parent)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.result = None

        self.dataset_label = dataset_label
        self.tree_data = tree_data
        self.flat_layers = flat_layers or []
        self.new_layer_var = tk.StringVar()

        main = ttk.Frame(self, padding=8)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)

        ttk.Label(main, text="Select an existing layer to append, or select a group/root and provide a new name.").grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )

        self.tree = ttk.Treeview(main, show="tree", selectmode="browse", height=10)
        self.tree.grid(row=1, column=0, sticky="nsew")

        if self.tree_data:
            root_id = self.tree.insert("", "end", text=self.dataset_label, values=("group", ""))
            self._build_tree_nodes(root_id, self.tree_data, "")
            self.tree.item(root_id, open=True)
        else:
            root_id = self.tree.insert("", "end", text=self.dataset_label, values=("group", ""))
            for layer_name in self.flat_layers:
                self.tree.insert(root_id, "end", text=layer_name, values=("layer", layer_name))
            self.tree.item(root_id, open=True)

        entry_frame = ttk.Frame(main)
        entry_frame.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ttk.Label(entry_frame, text="New layer name (optional):").grid(row=0, column=0, sticky="w")
        ttk.Entry(entry_frame, textvariable=self.new_layer_var, width=32).grid(row=1, column=0, sticky="w")

        button_frame = ttk.Frame(main)
        button_frame.grid(row=3, column=0, sticky="e", pady=(12, 0))
        ttk.Button(button_frame, text="OK", command=self._on_ok).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(button_frame, text="Cancel", command=self._on_cancel).grid(row=0, column=1)

        self.bind("<Return>", lambda _event: self._on_ok())
        self.bind("<Escape>", lambda _event: self._on_cancel())

        self.after(10, self._center_over_parent)
        self.grab_set()

    def _build_tree_nodes(self, parent_id, node, path_prefix):
        current_path = path_prefix
        for layer_name in node.get("layers", []):
            full_path = f"{current_path}/{layer_name}" if current_path else layer_name
            self.tree.insert(parent_id, "end", text=layer_name, values=("layer", full_path))
        for group in node.get("groups", []):
            group_path = f"{current_path}/{group['name']}" if current_path else group["name"]
            group_id = self.tree.insert(parent_id, "end", text=group["name"], values=("group", group_path))
            self._build_tree_nodes(group_id, group, group_path)

    def _center_over_parent(self):
        parent = self.master
        if not parent:
            return
        self.update_idletasks()
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = parent_x + max(0, (parent_w - width) // 2)
        y = parent_y + max(0, (parent_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_ok(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showerror("Selection Required", "Select a layer or group before continuing.")
            return
        item_id = selected[0]
        item_type, item_path = self.tree.item(item_id, "values")
        new_name = self.new_layer_var.get().strip()
        if new_name:
            if item_type == "layer":
                parent_id = self.tree.parent(item_id)
                item_type, item_path = self.tree.item(parent_id, "values")
            self.result = {"mode": "create", "group_path": item_path or "", "layer_name": new_name}
        else:
            if item_type != "layer":
                messagebox.showerror("Selection Required", "Select an existing layer to append.")
                return
            self.result = {"mode": "append", "layer_path": item_path}
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()

    @classmethod
    def prompt(cls, parent, dataset_label, tree_data=None, flat_layers=None):
        dialog = cls(parent, dataset_label, tree_data=tree_data, flat_layers=flat_layers)
        parent.wait_window(dialog)
        return dialog.result


class ArcGISLoginDialog(tk.Toplevel):
    """Dialog to collect ArcGIS Online portal credentials."""

    def __init__(
        self,
        parent,
        portal_url="",
        username="",
        query_text="",
        authenticate_callback=None,
        sso_authenticate_callback=None,
        sign_out_callback=None,
        show_query_input=True,
        oauth_client_id="",
    ):
        super().__init__(parent)
        self.title("ArcGIS Online Sign In")
        self.transient(parent)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.result = None
        self.authenticate_callback = authenticate_callback
        self.sso_authenticate_callback = sso_authenticate_callback
        self.sign_out_callback = sign_out_callback
        self.oauth_client_id = str(oauth_client_id or "").strip()
        self._minimum_dialog_width = 0
        self._minimum_dialog_height = 0
        self._size_buffer_pixels = 10
        self.show_query_input = bool(show_query_input)

        self.portal_var = tk.StringVar(value=portal_url)
        self.username_var = tk.StringVar(value=username)
        self.password_var = tk.StringVar()
        self.query_text_var = tk.StringVar(value=query_text)
        if self.sso_authenticate_callback is None:
            initial_status = "Enter credentials and select Sign In."
        else:
            initial_status = "Enter credentials for Sign In, or use Single Sign-On (via Browser)."
        self.status_var = tk.StringVar(value=initial_status)

        main = ttk.Frame(self, padding=8)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(1, weight=1)

        ttk.Label(main, text="Portal URL:").grid(row=0, column=0, sticky="e", padx=(0, 6), pady=4)
        portal_entry = ttk.Entry(main, textvariable=self.portal_var, width=54)
        portal_entry.grid(row=0, column=1, sticky="ew", pady=4)

        ttk.Label(main, text="Username:").grid(row=1, column=0, sticky="e", padx=(0, 6), pady=4)
        username_entry = ttk.Entry(main, textvariable=self.username_var, width=44)
        username_entry.grid(row=1, column=1, sticky="w", pady=4)

        ttk.Label(main, text="Password:").grid(row=2, column=0, sticky="e", padx=(0, 6), pady=4)
        password_entry = ttk.Entry(main, textvariable=self.password_var, width=44, show="*")
        password_entry.grid(row=2, column=1, sticky="w", pady=4)

        next_row_index = 3
        if self.show_query_input:
            ttk.Label(main, text="Layer query (optional):").grid(row=next_row_index, column=0, sticky="e", padx=(0, 6), pady=4)
            query_entry = ttk.Entry(main, textvariable=self.query_text_var, width=44)
            query_entry.grid(row=next_row_index, column=1, sticky="ew", pady=4)
            next_row_index += 1

        self.status_label = ttk.Label(
            main,
            textvariable=self.status_var,
            foreground="#1f4f82",
            wraplength=420,
            justify="left",
        )
        self.status_label.grid(row=next_row_index, column=0, columnspan=2, sticky="w", pady=(8, 0))

        button_frame = ttk.Frame(main)
        button_frame.grid(row=next_row_index + 1, column=0, columnspan=2, sticky="e", pady=(12, 0))
        self.sign_in_button = ttk.Button(button_frame, text="Sign In", command=self._on_ok)
        self.sign_in_button.grid(row=0, column=0, padx=(0, 6))
        self.sso_sign_in_button = None
        self.sign_out_button = None
        cancel_column = 1
        if self.sso_authenticate_callback is not None:
            self.sso_sign_in_button = ttk.Button(button_frame, text="Single Sign-On (via Browser)", command=self._on_sso_sign_in)
            self.sso_sign_in_button.grid(row=0, column=1, padx=(0, 6))
            cancel_column = 2
        if self.sign_out_callback is not None:
            self.sign_out_button = ttk.Button(button_frame, text="Sign Out", command=self._on_sign_out)
            self.sign_out_button.grid(row=0, column=cancel_column, padx=(0, 6))
            cancel_column += 1
        ttk.Button(button_frame, text="Cancel", command=self._on_cancel).grid(row=0, column=cancel_column)

        self.bind("<Return>", lambda _event: self._on_ok())
        self.bind("<Escape>", lambda _event: self._on_cancel())

        self.after(10, self._initialize_dialog_layout)
        self.grab_set()
        portal_entry.focus_set()

    def _initialize_dialog_layout(self):
        self._set_minimum_dialog_size(status_line_count=2)
        self._center_over_parent()

    def _set_minimum_dialog_size(self, status_line_count=2):
        self.update_idletasks()
        status_font = tkfont.Font(font=self.status_label.cget("font"))
        status_line_height = status_font.metrics("linespace")
        requested_width = self.winfo_reqwidth()
        requested_height = self.winfo_reqheight()
        minimum_height = requested_height + max(0, status_line_count - 1) * status_line_height

        self._minimum_dialog_width = requested_width
        self._minimum_dialog_height = minimum_height
        self.minsize(self._minimum_dialog_width, self._minimum_dialog_height)

    def _center_over_parent(self):
        parent = self.master
        if not parent:
            return
        self.update_idletasks()
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = parent_x + max(0, (parent_w - width) // 2)
        y = parent_y + max(0, (parent_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_ok(self):
        portal_url = self.portal_var.get().strip()
        username = self.username_var.get().strip()
        password = self.password_var.get()
        query_text = self.query_text_var.get().strip() if self.show_query_input else ""
        if not portal_url or not username or not password:
            messagebox.showerror("Sign In", "Portal URL, username, and password are required.")
            return
        if self.authenticate_callback is None:
            self.result = {"portal_url": portal_url, "username": username, "password": password, "query_text": query_text}
            self.destroy()
            return

        self._set_auth_buttons_enabled(False)
        self._set_status(f"Signing in to {portal_url} as {username}...")
        self.update_idletasks()
        try:
            login_result = self.authenticate_callback(
                portal_url,
                username,
                password,
                query_text,
                self._set_status,
                oauth_client_id=self.oauth_client_id,
            )
        except TypeError:
            login_result = self.authenticate_callback(portal_url, username, password, query_text, self._set_status)
        if login_result:
            self.result = login_result
            self.destroy()
            return

        self._set_auth_buttons_enabled(True)

    def _on_sso_sign_in(self):
        if self.sso_authenticate_callback is None:
            return
        portal_url = self.portal_var.get().strip()
        query_text = self.query_text_var.get().strip() if self.show_query_input else ""
        if not portal_url:
            messagebox.showerror("Sign In", "Portal URL is required.")
            return

        self._set_auth_buttons_enabled(False)
        self._set_status(f"Starting browser sign-in for {portal_url}...")
        self.update_idletasks()
        try:
            login_result = self.sso_authenticate_callback(
                portal_url,
                query_text=query_text,
                status_callback=self._set_status,
                oauth_client_id=self.oauth_client_id,
            )
        except TypeError:
            login_result = self.sso_authenticate_callback(
                portal_url,
                query_text,
                self._set_status,
                self.oauth_client_id,
            )
        if login_result:
            self.result = login_result
            self.destroy()
            return

        self._set_auth_buttons_enabled(True)

    def _on_cancel(self):
        self.result = None
        self.destroy()

    def _on_sign_out(self):
        if self.sign_out_callback is None:
            return
        self._set_auth_buttons_enabled(False)
        try:
            try:
                self.sign_out_callback(silent=True)
            except TypeError:
                self.sign_out_callback()
            self._set_status("Signed out. Local ArcGIS token cache cleared.")
        finally:
            self._set_auth_buttons_enabled(True)

    def _set_status(self, message):
        self.status_var.set(message)
        self.update_idletasks()
        required_width = max(self._minimum_dialog_width, self.winfo_reqwidth() + self._size_buffer_pixels)
        required_height = max(self._minimum_dialog_height, self.winfo_reqheight() + self._size_buffer_pixels)
        current_width = self.winfo_width()
        current_height = self.winfo_height()

        self.minsize(required_width, required_height)

        if required_width > current_width or required_height > current_height:
            self.geometry(f"{required_width}x{required_height}")

    def _set_auth_buttons_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        self.sign_in_button.configure(state=state)
        if self.sso_sign_in_button is not None:
            self.sso_sign_in_button.configure(state=state)
        if self.sign_out_button is not None:
            self.sign_out_button.configure(state=state)

    @classmethod
    def prompt(
        cls,
        parent,
        portal_url="",
        username="",
        query_text="",
        authenticate_callback=None,
        sso_authenticate_callback=None,
        sign_out_callback=None,
        show_query_input=True,
        oauth_client_id="",
    ):
        dialog = cls(
            parent,
            portal_url=portal_url,
            username=username,
            query_text=query_text,
            authenticate_callback=authenticate_callback,
            sso_authenticate_callback=sso_authenticate_callback,
            sign_out_callback=sign_out_callback,
            show_query_input=show_query_input,
            oauth_client_id=oauth_client_id,
        )
        parent.wait_window(dialog)
        return dialog.result


class ArcGISOAuthCodeDialog(tk.Toplevel):
    """Modal dialog for entering ArcGIS OAuth authorization code."""

    def __init__(self, parent, prompt_text, authorize_url):
        super().__init__(parent)
        self.title("ArcGIS Online SSO")
        self.transient(parent)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.result = None
        self._authorize_url = str(authorize_url or "").strip()

        self.code_var = tk.StringVar()
        self.status_var = tk.StringVar(
            value="Paste authorization code. Use 'Copy Sign-In URL' if browser did not launch."
        )

        main = ttk.Frame(self, padding=10)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)

        ttk.Label(
            main,
            text=str(prompt_text or ""),
            wraplength=520,
            justify="left",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))

        entry = ttk.Entry(main, textvariable=self.code_var, width=72)
        entry.grid(row=1, column=0, sticky="ew")

        self.status_label = ttk.Label(
            main,
            textvariable=self.status_var,
            foreground="#1f4f82",
            wraplength=520,
            justify="left",
        )
        self.status_label.grid(row=2, column=0, sticky="w", pady=(8, 0))

        button_frame = ttk.Frame(main)
        button_frame.grid(row=3, column=0, sticky="e", pady=(10, 0))
        ttk.Button(button_frame, text="Copy Sign-In URL", command=self._copy_url).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(button_frame, text="OK", command=self._on_ok).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(button_frame, text="Cancel", command=self._on_cancel).grid(row=0, column=2)

        self.bind("<Return>", lambda _event: self._on_ok())
        self.bind("<Escape>", lambda _event: self._on_cancel())
        self.after(10, self._center_over_parent)
        self.grab_set()
        entry.focus_set()

    def _center_over_parent(self):
        parent = self.master
        if not parent:
            return
        self.update_idletasks()
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = parent_x + max(0, (parent_w - width) // 2)
        y = parent_y + max(0, (parent_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _copy_url(self):
        if not self._authorize_url:
            self.status_var.set("No sign-in URL is available to copy.")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(self._authorize_url)
            self.status_var.set("Sign-in URL copied to clipboard.")
        except Exception:
            self.status_var.set("Unable to copy sign-in URL to clipboard.")

    def _on_ok(self):
        code_text = self.code_var.get().strip()
        if not code_text:
            self.status_var.set("Enter a code or paste the full callback URL.")
            return
        self.result = code_text
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()

    @classmethod
    def prompt(cls, parent, prompt_text, authorize_url):
        dialog = cls(parent, prompt_text=prompt_text, authorize_url=authorize_url)
        parent.wait_window(dialog)
        return dialog.result


class ArcGISLayerSelectionDialog(tk.Toplevel):
    """Dialog to select a hosted feature layer for upload."""

    def __init__(self, parent, portal_label, layers, initial_filter_text=""):
        super().__init__(parent)
        self.title("Select Hosted Feature Layer")
        self.transient(parent)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.result = None
        self.filter_text_var = tk.StringVar(value=initial_filter_text)
        self._all_layers = list(layers)

        self.layer_lookup = {}

        main = ttk.Frame(self, padding=8)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)

        ttk.Label(main, text="Select an editable polygon layer to receive the AOI features.").grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )

        filter_frame = ttk.Frame(main)
        filter_frame.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        filter_frame.columnconfigure(1, weight=1)
        ttk.Label(filter_frame, text="Filter (title or item id):").grid(row=0, column=0, sticky="w", padx=(0, 6))
        filter_entry = ttk.Entry(filter_frame, textvariable=self.filter_text_var, width=36)
        filter_entry.grid(row=0, column=1, sticky="ew")
        ttk.Button(filter_frame, text="Apply", command=self._populate_tree).grid(row=0, column=2, padx=(6, 0))

        self.tree = ttk.Treeview(main, show="tree", selectmode="browse", height=12)
        self.tree.grid(row=2, column=0, sticky="nsew")

        self.portal_label = portal_label
        self._populate_tree()

        button_frame = ttk.Frame(main)
        button_frame.grid(row=3, column=0, sticky="e", pady=(12, 0))
        ttk.Button(button_frame, text="OK", command=self._on_ok).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(button_frame, text="Cancel", command=self._on_cancel).grid(row=0, column=1)

        self.bind("<Return>", lambda _event: self._on_ok())
        self.bind("<Escape>", lambda _event: self._on_cancel())
        self.bind("<Control-f>", lambda _event: filter_entry.focus_set())
        filter_entry.bind("<Return>", self._on_filter_entry_return)

        self.after(10, self._center_over_parent)
        self.grab_set()

    def _on_filter_entry_return(self, _event):
        self._populate_tree()
        return "break"

    def _populate_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.layer_lookup = {}

        filter_text = self.filter_text_var.get().strip().lower()
        root_id = self.tree.insert("", "end", text=self.portal_label, values=("root", ""))
        item_nodes = {}

        for layer_info in self._all_layers:
            if filter_text:
                searchable_text = " ".join(
                    [
                        layer_info.get("item_title", ""),
                        layer_info.get("item_id", ""),
                        layer_info.get("layer_name", ""),
                    ]
                ).lower()
                if filter_text not in searchable_text:
                    continue
            item_title = layer_info["item_label"]
            if item_title not in item_nodes:
                item_nodes[item_title] = self.tree.insert(
                    root_id,
                    "end",
                    text=item_title,
                    values=("service", item_title),
                )
            layer_text = f"{layer_info['layer_name']} ({layer_info['geometry_type']})"
            layer_id = self.tree.insert(
                item_nodes[item_title],
                "end",
                text=layer_text,
                values=("layer", layer_info["layer_name"]),
            )
            self.layer_lookup[layer_id] = layer_info

        self.tree.item(root_id, open=True)
        for node_id in item_nodes.values():
            self.tree.item(node_id, open=True)

    def _center_over_parent(self):
        parent = self.master
        if not parent:
            return
        self.update_idletasks()
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = parent_x + max(0, (parent_w - width) // 2)
        y = parent_y + max(0, (parent_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_ok(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showerror("Selection Required", "Select a hosted feature layer before continuing.")
            return
        item_id = selected[0]
        if item_id not in self.layer_lookup:
            messagebox.showerror("Selection Required", "Select a hosted feature layer (not a folder) to continue.")
            return
        selected_layer = dict(self.layer_lookup[item_id])
        selected_layer["filter_text"] = self.filter_text_var.get().strip()
        self.result = selected_layer
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.destroy()

    @classmethod
    def prompt(cls, parent, portal_label, layers, initial_filter_text=""):
        dialog = cls(parent, portal_label, layers, initial_filter_text=initial_filter_text)
        parent.wait_window(dialog)
        return dialog.result


class ReferencePointDialog(simpledialog.Dialog):
    """Dialog to capture map coordinates and input CRS for a reference point."""

    def __init__(self, parent, epsg_options, initial_epsg_code=None):
        self.parent_app = parent
        self.epsg_options = epsg_options
        self.x_var = tk.StringVar()
        self.y_var = tk.StringVar()
        self.display_options = [f"{code} - {label}" for code, label in epsg_options]
        default_display = self.display_options[0] if self.display_options else ""
        if initial_epsg_code is not None:
            for (code, _), display in zip(epsg_options, self.display_options):
                if str(code) == str(initial_epsg_code):
                    default_display = display
                    break
        self.epsg_var = tk.StringVar(value=default_display)
        self.display_to_epsg = {display: code for (code, _), display in zip(epsg_options, self.display_options)}
        self.proc = None
        self.conn = None
        self._ipc_polling_active = False
        self._map_picker_log_path = None
        # Keep map picker open after clicks so users can refine selections;
        # it is closed when the dialog is confirmed/cancelled/destroyed.
        self._auto_close_map_picker = False
        super().__init__(parent, title="Map Coordinates")

    def body(self, master):
        instruction = (
            "Enter X and Y coordinates (DMS (dd mm ss.ss NSEW), DD (dd.dd) or projected coordinates (mmmm.mm)) "
            "which correspond with the clicked point on the map image, or use one of the coordinate source buttons. "
            "Verify that the EPSG code for the coordinates is correct."
        )
        ttk.Label(master, text=instruction, wraplength=420, justify="left").grid(
            row=0, column=0, columnspan=3, sticky="w", padx=(3,3), pady=(0, 10)
        )

        ttk.Label(master, text="X / Easting:").grid(row=1, column=0, sticky="e", padx=(0, 6))
        x_entry = ttk.Entry(master, width=28, textvariable=self.x_var)
        x_entry.grid(row=1, column=1, sticky="w")

        ttk.Label(master, text="Y / Northing:").grid(row=2, column=0, sticky="e", padx=(0, 6), pady=(6, 0))
        y_entry = ttk.Entry(master, width=28, textvariable=self.y_var)
        y_entry.grid(row=2, column=1, sticky="w", pady=(6, 0))

        coordinate_source_frame = ttk.Frame(master)
        coordinate_source_frame.grid(
            row=1,
            column=2,
            rowspan=2,
            sticky="nsew",
            padx=(3, 6),
            pady=(3, 3),
        )
        # Portal settings are read from the package-adjacent JSON file so
        # webmap and portal defaults can be changed externally without editing code.
        ttk.Button(
            coordinate_source_frame,
            text="Coordinate\nfrom map...",
            command=self.open_map_picker,
        ).grid(row=0, column=0, sticky="ew")
        ttk.Button(
            coordinate_source_frame,
            text="Enter Carter\nCoordinate...",
            command=self.open_carter_coordinate,
        ).grid(row=0, column=1, sticky="ew", pady=(0, 0))

        ttk.Label(master, text="Input EPSG:").grid(row=3, column=0, sticky="e", padx=(0, 6), pady=(10, 0))
        self.epsg_combo = ttk.Combobox(
            master,
            textvariable=self.epsg_var,
            values=self.display_options,
            state="readonly",
            width=50,
        )
        self.epsg_combo.grid(row=3, column=1, columnspan=2, sticky="w", pady=(10, 0))

        return x_entry

    def open_carter_coordinate(self):
        """Populate this reference point from a Tennessee Carter coordinate."""
        memory = getattr(self.parent_app, "carter_input_memory", None)
        dialog = CarterCoordinateDialog(self, initial_values=memory)
        result = getattr(dialog, "result", None)
        if not result:
            return

        memory_keys = (
            "section",
            "township",
            "range",
            "ns_feet",
            "ns_line",
            "ew_feet",
            "ew_line",
        )
        self.parent_app.carter_input_memory = {
            key: result[key] for key in memory_keys
        }
        self._populate_nad27_coordinate(
            latitude=result["nad27_lat"],
            longitude=result["nad27_lon"],
        )

    def _populate_nad27_coordinate(self, latitude, longitude):
        """Fill X/Y in longitude/latitude order and select NAD27 geographic."""
        self.x_var.set(f"{float(longitude):.10f}")
        self.y_var.set(f"{float(latitude):.10f}")
        self._set_epsg_combo_by_code("4267")

    def _load_map_picker_settings(self):
        settings_path = user_data_path(PORTAL_SETTINGS_FILENAME)
        packaged_settings_path = package_resource_path(PORTAL_SETTINGS_FILENAME)
        legacy_settings_path = package_resource_path(LEGACY_PORTAL_SETTINGS_FILENAME)
        default_settings = {
            "portal_url": "https://tdec.maps.arcgis.com",
            "username": "andrew.wunderlich_tdec",
            "webmap_id": "19f77856107a40c3a15064361f14d280",
            "oauth_client_id": "",
            "oauth_client_secret": "",
            "oauth_redirect_uri": DEFAULT_ARCGIS_OAUTH_REDIRECT_URI,
            "oauth_expiration_minutes": 20160,
        }
        try:
            settings_path.parent.mkdir(parents=True, exist_ok=True)
            settings_to_read = next(
                (
                    path
                    for path in (
                        settings_path,
                        legacy_settings_path,
                        packaged_settings_path,
                    )
                    if path.exists()
                ),
                None,
            )
            if settings_to_read is not None:
                with open(settings_to_read, "r", encoding="utf-8") as settings_file:
                    loaded_settings = json.load(settings_file)
                if isinstance(loaded_settings, dict):
                    default_settings.update({k: v for k, v in loaded_settings.items() if v is not None})
                if settings_to_read != settings_path:
                    with open(settings_path, "w", encoding="utf-8") as settings_file:
                        json.dump(default_settings, settings_file, indent=2)
            else:
                with open(settings_path, "w", encoding="utf-8") as settings_file:
                    json.dump(default_settings, settings_file, indent=2)
        except Exception:
            pass
        return default_settings

    def _get_arcgis_token(self):
        session = getattr(self.parent_app, "arcgis_session", None)
        if not isinstance(session, dict):
            return None
        gis = session.get("gis")
        if gis is None:
            return None
        try:
            return getattr(gis._con, "token", None)
        except Exception:
            return None

    def _can_access_webmap_item(self, portal_url, webmap_item_id, token=None):
        request_url = f"{portal_url.rstrip('/')}/sharing/rest/content/items/{webmap_item_id}"
        request_params = {"f": "json"}
        if token:
            request_params["token"] = token
        request_url = f"{request_url}?{urlencode(request_params)}"

        try:
            with urlopen(request_url, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except URLError:
            return False
        except Exception:
            return False

        if not isinstance(payload, dict):
            return False
        if payload.get("error"):
            return False
        return bool(payload.get("id"))

    def _prompt_for_map_picker_sign_in(self, portal_url, username):
        actions = getattr(self.parent_app, "actions", None)
        authenticate_callback = getattr(actions, "_authenticate_arcgis_login", None)
        sso_authenticate_callback = getattr(actions, "_authenticate_arcgis_sso_login", None)
        sign_out_callback = getattr(actions, "sign_out_arcgis", None)
        if authenticate_callback is None:
            messagebox.showerror("Map Picker", "ArcGIS Online sign-in is not available in this session.")
            return None
        settings = self._load_map_picker_settings()
        oauth_client_id = str(settings.get("oauth_client_id", "") or "").strip()
        if not oauth_client_id:
            current_session = getattr(self.parent_app, "arcgis_session", None)
            if isinstance(current_session, dict):
                oauth_client_id = str(current_session.get("oauth_client_id", "") or "").strip()

        login_result = ArcGISLoginDialog.prompt(
            self.parent_app,
            portal_url=portal_url,
            username=username,
            query_text="",
            authenticate_callback=authenticate_callback,
            sso_authenticate_callback=sso_authenticate_callback,
            sign_out_callback=sign_out_callback,
            show_query_input=False,
            oauth_client_id=oauth_client_id,
        )
        if not login_result:
            return None

        self.parent_app.arcgis_session = login_result
        self.parent_app.update_arcgis_status_label()
        return login_result

    def _resolve_map_picker_auth(self, portal_url, webmap_item_id, username):
        actions = getattr(self.parent_app, "actions", None)
        refresh_callback = getattr(actions, "_refresh_arcgis_access_token_if_possible", None)
        if callable(refresh_callback):
            refreshed_session = refresh_callback(
                existing_session=getattr(self.parent_app, "arcgis_session", None),
                portal_url=portal_url,
                query_text="",
            )
            if isinstance(refreshed_session, dict):
                self.parent_app.arcgis_session = refreshed_session
                self.parent_app.update_arcgis_status_label()

        current_token = self._get_arcgis_token()
        if self._can_access_webmap_item(portal_url, webmap_item_id, token=current_token):
            return portal_url, current_token

        login_result = self._prompt_for_map_picker_sign_in(portal_url, username)
        if not login_result:
            return None, None

        resolved_portal_url = login_result.get("portal_url", portal_url)
        resolved_token = self._get_arcgis_token()
        if self._can_access_webmap_item(resolved_portal_url, webmap_item_id, token=resolved_token):
            return resolved_portal_url, resolved_token

        messagebox.showerror(
            "Map Picker",
            "The selected webmap could not be accessed after sign-in. "
            "Verify portal URL, webmap ID, and account permissions.",
        )
        return None, None

    def open_map_picker(self):
        if self.proc is not None and self.proc.is_alive():
            return

        settings = self._load_map_picker_settings()
        map_html_path = os.path.join(os.path.dirname(__file__), "georef_agol_map.html")
        portal_url = settings.get("portal_url", "https://tdec.maps.arcgis.com")
        webmap_item_id = settings.get("webmap_id", "19f77856107a40c3a15064361f14d280")
        username = settings.get("username", "")

        portal_url, agol_token = self._resolve_map_picker_auth(portal_url, webmap_item_id, username)
        if not portal_url:
            return

        # pywebview must run on the child process main thread on Windows; we launch
        # a dedicated process and communicate with Tk via an mp.Pipe + after polling.
        from .georef_map_picker import create_map_picker_log_path, run_map_picker

        try:
            self._map_picker_log_path = create_map_picker_log_path()
        except OSError as exc:
            messagebox.showerror(
                "Map Picker Error",
                "The Map Picker could not be opened.\n\n"
                f"Reason: A diagnostic log could not be created: {exc}",
            )
            return

        parent_conn, child_conn = mp.Pipe()
        self.conn = parent_conn

        self.proc = mp.Process(
            target=run_map_picker,
            args=(
                child_conn,
                map_html_path,
                webmap_item_id,
                portal_url,
                agol_token,
                str(self._map_picker_log_path),
            ),
            daemon=True,
        )
        try:
            self.proc.start()
        except Exception as exc:
            child_conn.close()
            self.proc = None
            self._show_map_picker_failure(f"The Map Picker process could not start: {exc}")
            return
        child_conn.close()
        self._ipc_polling_active = True
        self.after(100, self._poll_ipc)

    def close_map_picker(self):
        conn = self.conn
        proc = self.proc
        self.conn = None
        self.proc = None
        self._ipc_polling_active = False

        if conn is not None:
            try:
                conn.send({"type": "command", "name": "close"})
            except Exception:
                pass

        if proc is not None:
            proc.join(timeout=1.2)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=1.0)

        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _poll_ipc(self):
        if not self._ipc_polling_active or not self.winfo_exists():
            return
        try:
            if self.conn and self.conn.poll():
                message = self.conn.recv()
                self._handle_map_msg(message)
                if not self._ipc_polling_active:
                    return
            elif self.proc is not None and not self.proc.is_alive():
                exit_code = self.proc.exitcode
                self._show_map_picker_failure(
                    f"The Map Picker process exited unexpectedly (code {exit_code})."
                )
                return
        except (EOFError, OSError) as exc:
            self._show_map_picker_failure(
                f"Communication with the Map Picker process failed: {exc}"
            )
            return
        except Exception as exc:
            if "NoneType" in str(exc) and "poll" in str(exc):
                return
            self._show_map_picker_failure(str(exc))
            return
        self.after(100, self._poll_ipc)

    def _show_map_picker_failure(self, reason, log_path=None):
        diagnostic_path = log_path or self._map_picker_log_path
        self.close_map_picker()
        message = (
            "The Map Picker could not be opened.\n\n"
            f"Reason: {reason or 'Unknown Map Picker error.'}"
        )
        if diagnostic_path:
            message += f"\n\nDiagnostic log:\n{diagnostic_path}"
        messagebox.showerror("Map Picker Error", message)

    def _handle_map_msg(self, msg):
        if not isinstance(msg, dict):
            return
        msg_type = msg.get("type")
        if msg_type == "click":
            source = msg.get("source") if isinstance(msg.get("source"), dict) else msg
            source_x = source.get("x")
            source_y = source.get("y")
            source_wkid = source.get("wkid")
            if source_x is not None:
                self.x_var.set(str(source_x))
            if source_y is not None:
                self.y_var.set(str(source_y))
            self._set_epsg_combo_by_code(source_wkid)
            if self._auto_close_map_picker:
                self.close_map_picker()
        elif msg_type == "error":
            error_message = str(msg.get("message") or "Unknown map picker error.")
            self._show_map_picker_failure(error_message, msg.get("log_path"))
        elif msg_type == "closed":
            self.close_map_picker()

    def _set_epsg_combo_by_code(self, wkid):
        # EPSG combobox values are "{code} - {label}"; we match only the leading
        # code so a returned WKID like 3857 selects "3857 - WGS 84 / Pseudo-Mercator".
        if wkid is None:
            return
        target_code = str(wkid)
        for display_text in self.display_options:
            leading_code = display_text.split("-", 1)[0].strip()
            if leading_code == target_code:
                self.epsg_var.set(display_text)
                return

    def cancel(self, event=None):
        self.close_map_picker()
        super().cancel(event)

    def destroy(self):
        self.close_map_picker()
        super().destroy()

    def validate(self):
        if not self.x_var.get().strip() or not self.y_var.get().strip():
            messagebox.showerror("Invalid input", "Both X/Easting and Y/Northing are required.")
            return False
        return True

    def apply(self):
        selected_display = self.epsg_var.get()
        epsg_code = self.display_to_epsg.get(selected_display, selected_display.split()[0])
        self.result = {
            "x": self.x_var.get(),
            "y": self.y_var.get(),
            "epsg": epsg_code,
        }


class AzimuthReferencePointDialog(ReferencePointDialog):
    """Reference point dialog with azimuth line options."""

    def __init__(self, parent, epsg_options, initial_epsg_code=None):
        self.selected_action = None
        super().__init__(parent, epsg_options, initial_epsg_code=initial_epsg_code)

    def buttonbox(self):
        box = ttk.Frame(self)
        box.pack(side=tk.BOTTOM, fill=tk.X, pady=(14, 0))
        box.columnconfigure(1, weight=1)

        ttk.Label(
            box,
            text=(
                "Choose how to draw the azimuth line. Ref Point Origin uses the "
                "clicked point as the origin. New Origin lets you pick two new "
                "points connected by a dashed line."
            ),
            wraplength=360,
            justify="left",
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=4, pady=(0, 8))

        ref_button = ttk.Button(box, text="Ref Point Origin", command=lambda: self._choose_action("reference_origin"))
        ref_button.grid(row=1, column=0, padx=(6, 6), pady=6, sticky="w")

        new_origin_button = ttk.Button(box, text="New Origin", command=lambda: self._choose_action("new_origin"))
        new_origin_button.grid(row=1, column=1, padx=(0, 6), pady=6, sticky="w")

        cancel_button = ttk.Button(box, text="Cancel", command=self._on_cancel)
        cancel_button.grid(row=1, column=2, padx=(6, 6), pady=6, sticky="e")

        self.bind("<Escape>", lambda _event: self._on_cancel())

    def _choose_action(self, action):
        if not self.validate():
            return
        self.selected_action = action
        self.apply()
        self.destroy()

    def _on_cancel(self):
        self.result = None
        self.selected_action = None
        self.destroy()

    def apply(self):
        super().apply()
        if self.result is not None:
            self.result["action"] = self.selected_action


class AzimuthOrientationDialog(simpledialog.Dialog):
    """Prompt for azimuth type selection."""

    def __init__(self, parent):
        self.orientation_var = tk.StringVar(value="NORTH")
        super().__init__(parent, title="Azimuth Orientation")

    def body(self, master):
        ttk.Label(master, text="Select the azimuth direction for the drawn line.").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )
        ttk.Radiobutton(
            master, text="North", value="NORTH", variable=self.orientation_var
        ).grid(row=1, column=0, sticky="w", padx=(0, 12))
        ttk.Radiobutton(
            master, text="East", value="EAST", variable=self.orientation_var
        ).grid(row=1, column=1, sticky="w")
        return master

    def apply(self):
        self.result = self.orientation_var.get()


class ProjectionDialog(simpledialog.Dialog):
    """Dialog to set or clear the map projection using EPSG or CRS files."""

    def __init__(
        self,
        parent,
        epsg_options,
        initial_epsg_code=None,
        initial_projection_name=None,
        initial_projection_units=None,
    ):
        self.epsg_options = epsg_options
        self.display_options = [f"{code} - {label}" for code, label in epsg_options]
        self.display_to_epsg = {display: code for (code, _), display in zip(epsg_options, self.display_options)}
        self.epsg_var = tk.StringVar()
        self.current_projection_var = tk.StringVar(value="")
        self.current_projection_name = None
        self.current_projection_units = None
        self.current_projection_epsg = str(initial_epsg_code).strip() if initial_epsg_code is not None else None
        self._projection_loaded_from_file = False
        self.clear_requested = False

        if initial_epsg_code is not None:
            initial_epsg_code = str(initial_epsg_code)
            for display_text, epsg_code in self.display_to_epsg.items():
                if str(epsg_code) == initial_epsg_code:
                    self.epsg_var.set(display_text)
                    break
            if not self.epsg_var.get():
                self.epsg_var.set(initial_epsg_code)

        if initial_projection_name or initial_projection_units:
            self.current_projection_name = str(initial_projection_name or "").strip() or None
            self.current_projection_units = str(initial_projection_units or "").strip() or None
        elif self.current_projection_epsg:
            self._set_current_projection_metadata(self.current_projection_epsg)

        super().__init__(parent, title="Set Projection")

    def body(self, master):
        instruction = (
            "Select a projection from the list, enter a EPSG/WKID value, or load an Esri PRJ or PROJJSON definition. "
            "Use Clear Projection to remove the current projection."
        )
        ttk.Label(master, text=instruction, wraplength=485, justify="left").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 10)
        )

        ttk.Label(master, text="Projection EPSG/WKID:").grid(row=1, column=0, sticky="e", padx=(0, 6))
        self.epsg_combo = ttk.Combobox(
            master,
            textvariable=self.epsg_var,
            values=self.display_options,
            state="normal",
            width=34,
        )
        self.epsg_combo.grid(row=1, column=1, sticky="w")
        self.epsg_combo.bind("<<ComboboxSelected>>", self._on_epsg_selected)

        ttk.Button(master, text="Load PRJ/PROJJSON", command=self._on_load_projection_file).grid(
            row=1, column=2, sticky="w", padx=(8, 0)
        )

        ttk.Label(master, text="Current definition:").grid(row=2, column=0, sticky="ne", padx=(0, 6), pady=(8, 0))
        self.current_projection_label = ttk.Label(
            master,
            textvariable=self.current_projection_var,
            wraplength=350,
            justify="left",
        )
        self.current_projection_label.grid(row=2, column=1, columnspan=2, sticky="w", pady=(8, 0))
        self._refresh_current_projection_display()

        return self.epsg_combo

    def buttonbox(self):
        box = ttk.Frame(self)
        box.pack(side=tk.BOTTOM, fill=tk.X, pady=(14, 6))

        ttk.Button(box, text="OK", command=self.ok).pack(side=tk.LEFT, padx=(4, 6))
        ttk.Button(box, text="Clear Projection", command=self._on_clear).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(box, text="Cancel", command=self.cancel).pack(side=tk.LEFT)

        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)

    def _on_epsg_selected(self, _event=None):
        if self.epsg_var.get() in self.display_to_epsg:
            selected_epsg = str(self.display_to_epsg[self.epsg_var.get()])
            self._projection_loaded_from_file = False
            self._set_current_projection_metadata(selected_epsg)
            self._refresh_current_projection_display()

    def _set_current_projection_metadata(self, epsg_code):
        epsg_text = str(epsg_code or "").strip()
        if not epsg_text:
            self.current_projection_name = None
            self.current_projection_units = None
            self.current_projection_epsg = None
            return

        self.current_projection_epsg = epsg_text
        resolved_name = None
        resolved_unit = None
        try:
            projection_info = epsg_pyproj(epsg_text)
            if isinstance(projection_info, tuple) and len(projection_info) == 2:
                resolved_name, resolved_unit = projection_info
        except Exception:
            resolved_name = None
            resolved_unit = None

        self.current_projection_name = resolved_name
        self.current_projection_units = resolved_unit

    def _refresh_current_projection_display(self):
        if not self.current_projection_epsg:
            self.current_projection_var.set("No projection selected.")
            return
        self.current_projection_var.set(
            f"Name: {self.current_projection_name or 'Unknown'}\n"
            f"EPSG/WKID: {self.current_projection_epsg}\n"
            f"Units: {self.current_projection_units or 'Unknown'}"
        )

    def _on_load_projection_file(self):
        from pyproj import CRS

        file_path = filedialog.askopenfilename(
            parent=self,
            title="Load Projection Definition",
            filetypes=[("Projection files", "*.prj *.projjson *.json"), ("All files", "*.*")],
        )
        if not file_path:
            return

        try:
            _, extension = os.path.splitext(file_path)
            extension = extension.lower()
            with open(file_path, "r", encoding="utf-8") as projection_file:
                projection_text = projection_file.read()
            if extension == ".prj":
                loaded_crs = CRS.from_wkt(projection_text)
            else:
                loaded_crs = CRS.from_json(projection_text)

            coordinate_system_json = loaded_crs.coordinate_system.to_json_dict() if loaded_crs.coordinate_system else {}
            axis_items = coordinate_system_json.get("axis", []) if isinstance(coordinate_system_json, dict) else []
            axis_units = []
            for axis_item in axis_items:
                unit_value = axis_item.get("unit")
                if isinstance(unit_value, dict):
                    axis_units.append(str(unit_value.get("name", "unknown")))
                elif unit_value:
                    axis_units.append(str(unit_value))
            unique_units = list(dict.fromkeys(axis_units))

            self.current_projection_name = loaded_crs.name
            self.current_projection_units = unique_units[0] if unique_units else "unknown"
            authority_epsg = loaded_crs.to_epsg(min_confidence=25)
            self.current_projection_epsg = str(authority_epsg) if authority_epsg else None
            self._projection_loaded_from_file = True

            if self.current_projection_epsg:
                self.epsg_var.set(self.current_projection_epsg)
            self.current_projection_var.set(
                f"{os.path.basename(file_path)}\n"
                f"Name: {self.current_projection_name}\n"
                f"Detected EPSG: {self.current_projection_epsg or 'None (custom CRS)'}\n"
                f"Units: {self.current_projection_units}"
            )
        except Exception as exc:
            messagebox.showerror("Projection file error", f"Unable to load projection file:\n{exc}", parent=self)

    def _on_clear(self):
        self.clear_requested = True
        self.result = {"clear": True}
        self.destroy()

    def validate(self):
        if self.clear_requested:
            return True

        epsg_text = self.epsg_var.get().strip()
        if epsg_text in self.display_to_epsg:
            epsg_text = str(self.display_to_epsg[epsg_text])
        elif " - " in epsg_text:
            epsg_text = epsg_text.split(" - ", 1)[0].strip()

        if self._projection_loaded_from_file and not epsg_text:
            messagebox.showerror(
                "EPSG required",
                "Loaded projection definitions need a datum/projection EPSG for coordinate conversion.\n"
                "Select, enter, or load a projection with a valid EPSG/WKID datum value.",
                parent=self,
            )
            return False

        if not epsg_text:
            self.result = {"clear": True}
            return True

        if not epsg_text.isdigit():
            messagebox.showerror("Invalid projection", "EPSG/WKID must be numeric.", parent=self)
            return False

        if str(self.current_projection_epsg or "") != epsg_text:
            self._projection_loaded_from_file = False
            self._set_current_projection_metadata(epsg_text)
            self._refresh_current_projection_display()

        self._validated_epsg = epsg_text
        return True

    def apply(self):
        if getattr(self, "clear_requested", False):
            self.result = {"clear": True}
            return

        epsg_code = getattr(self, "_validated_epsg", self.epsg_var.get().strip())
        use_loaded_metadata = (
            bool(self.current_projection_var.get())
            and self.current_projection_epsg is not None
            and str(epsg_code) == str(self.current_projection_epsg)
        )
        projection_name = self.current_projection_name if use_loaded_metadata else None
        projection_units = self.current_projection_units if use_loaded_metadata else None
        self.result = {
            "clear": False,
            "epsg": epsg_code,
            "name": projection_name,
            "units": projection_units,
        }

    @classmethod
    def prompt(
        cls,
        parent,
        epsg_options,
        initial_epsg_code=None,
        initial_projection_name=None,
        initial_projection_units=None,
    ):
        dialog = cls(
            parent,
            epsg_options,
            initial_epsg_code=initial_epsg_code,
            initial_projection_name=initial_projection_name,
            initial_projection_units=initial_projection_units,
        )
        return dialog.result


class OutputFileNameDefaultsDialog(simpledialog.Dialog):
    """Prompt for per-output filename templates with schema-tag insertion."""

    TAG_PATTERN = re.compile(r"<\s*([^<>]+?)\s*>")

    def __init__(self, parent, initial_values=None, available_fields=None, parsed_attributes=None):
        initial_values = initial_values or {}
        self.available_fields = [str(field).strip() for field in (available_fields or []) if str(field).strip()]
        self.parsed_attributes = dict(parsed_attributes or {})
        self.georef_json_var = tk.StringVar(value=str(initial_values.get("georef_json", "") or ""))
        self.feature_export_var = tk.StringVar(value=str(initial_values.get("feature_export", "") or ""))
        self.world_file_var = tk.StringVar(value=str(initial_values.get("world_file", "") or ""))
        self.preview_vars = {
            "georef_json": tk.StringVar(value=""),
            "feature_export": tk.StringVar(value=""),
            "world_file": tk.StringVar(value=""),
        }
        self.template_vars = {
            "georef_json": self.georef_json_var,
            "feature_export": self.feature_export_var,
            "world_file": self.world_file_var,
        }
        self.template_labels = {
            "georef_json": "Georeferencing JSON",
            "feature_export": "Feature exports",
            "world_file": "World files",
        }
        self._entry_widgets = {}
        self._active_template_key = "georef_json"
        super().__init__(parent, title="Output File Name Templates")

    def body(self, master):
        master.columnconfigure(0, weight=1)
        master.columnconfigure(1, weight=0)
        fields_frame = ttk.Frame(master)
        fields_frame.grid(row=0, column=0, sticky="nsew")
        fields_frame.columnconfigure(1, weight=1)

        ttk.Label(
            fields_frame,
            text=(
                "Create optional filename templates. Use tags from the right list with angle brackets.\n"
                "Example: <attr1>_<attr5>_AOI_<attr2>\n"
                "Leave a template blank to use the current input image base name."
            ),
            wraplength=460,
            justify="left",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        row_index = 1
        for key in ("georef_json", "feature_export", "world_file"):
            ttk.Label(fields_frame, text=f"{self.template_labels[key]}:").grid(
                row=row_index, column=0, sticky="e", padx=(0, 6), pady=(3, 0)
            )
            entry_widget = ttk.Entry(fields_frame, width=46, textvariable=self.template_vars[key])
            entry_widget.grid(row=row_index, column=1, sticky="ew", pady=(3, 0))
            entry_widget.bind("<FocusIn>", lambda _event, target_key=key: self._set_active_template(target_key))
            entry_widget.bind("<Button-1>", lambda _event, target_key=key: self._set_active_template(target_key), add="+")
            self._entry_widgets[key] = entry_widget
            row_index += 1

            ttk.Label(
                fields_frame,
                textvariable=self.preview_vars[key],
                justify="left",
                foreground="#555555",
            ).grid(row=row_index, column=1, sticky="w", pady=(1, 5))
            row_index += 1

        tags_frame = ttk.LabelFrame(master, text="Schema Tags")
        tags_frame.grid(row=0, column=1, sticky="ns", padx=(12, 0))
        tags_frame.rowconfigure(1, weight=1)
        tags_frame.columnconfigure(0, weight=1)

        ttk.Label(tags_frame, text="Double-click or insert selected tag").grid(
            row=0, column=0, sticky="w", padx=6, pady=(4, 4)
        )
        self.tags_listbox = tk.Listbox(tags_frame, height=10, exportselection=False)
        self.tags_listbox.grid(row=1, column=0, sticky="nsew", padx=6)
        for field_name in self.available_fields:
            self.tags_listbox.insert(tk.END, f"<{field_name}>")
        self.tags_listbox.bind("<Double-1>", self._insert_selected_tag)
        ttk.Button(tags_frame, text="Insert Tag", command=self._insert_selected_tag).grid(
            row=2, column=0, sticky="ew", padx=6, pady=(6, 6)
        )

        for template_var in self.template_vars.values():
            template_var.trace_add("write", self._on_template_changed)
        self._update_preview_labels()
        return self._entry_widgets["georef_json"]

    def _set_active_template(self, template_key):
        if template_key in self._entry_widgets:
            self._active_template_key = template_key

    def _insert_selected_tag(self, _event=None):
        selection = self.tags_listbox.curselection() if getattr(self, "tags_listbox", None) else ()
        if not selection:
            return
        tag_text = str(self.tags_listbox.get(selection[0]))
        target_entry = self._entry_widgets.get(self._active_template_key)
        if target_entry is None:
            return
        insert_index = target_entry.index(tk.INSERT)
        current_text = self.template_vars[self._active_template_key].get()
        updated_text = f"{current_text[:insert_index]}{tag_text}{current_text[insert_index:]}"
        self.template_vars[self._active_template_key].set(updated_text)
        target_entry.focus_set()
        target_entry.icursor(insert_index + len(tag_text))

    def _on_template_changed(self, *_args):
        self._update_preview_labels()

    @classmethod
    def _render_template(cls, template_text, parsed_attributes):
        missing_fields = set()

        def _replace(match_obj):
            raw_field_name = str(match_obj.group(1) or "").strip()
            if not raw_field_name:
                return ""
            value = parsed_attributes.get(raw_field_name)
            if value is None:
                missing_fields.add(raw_field_name)
                return ""
            text_value = str(value).strip()
            if text_value == "":
                missing_fields.add(raw_field_name)
            return text_value

        rendered_text = cls.TAG_PATTERN.sub(_replace, str(template_text or ""))
        return rendered_text.strip(), sorted(missing_fields)

    def _update_preview_labels(self):
        for key, template_var in self.template_vars.items():
            template_text = str(template_var.get() or "").strip()
            if not template_text:
                self.preview_vars[key].set("Preview: (uses input image base name)")
                continue
            rendered_text, missing_fields = self._render_template(template_text, self.parsed_attributes)
            if missing_fields:
                self.preview_vars[key].set(
                    f"Preview: {rendered_text or '(empty)'}   Missing: {', '.join(missing_fields)}"
                )
            else:
                self.preview_vars[key].set(f"Preview: {rendered_text or '(empty)'}")

    def validate(self):
        invalid_pattern = re.compile(r"[<>:\"/\\|?*]")
        for label_text, value in (
            ("Georeferencing JSON", self.georef_json_var.get()),
            ("Feature exports", self.feature_export_var.get()),
            ("World files", self.world_file_var.get()),
        ):
            cleaned = str(value or "").strip()
            cleaned_without_tags = self.TAG_PATTERN.sub("", cleaned)
            if cleaned_without_tags and invalid_pattern.search(cleaned_without_tags):
                messagebox.showerror(
                    "Invalid name",
                    f"{label_text} base name cannot contain path or wildcard characters.",
                    parent=self,
                )
                return False
        return True

    def apply(self):
        self.result = {
            "georef_json": self.georef_json_var.get().strip(),
            "feature_export": self.feature_export_var.get().strip(),
            "world_file": self.world_file_var.get().strip(),
        }


class GeoRefActions:
    """Encapsulate command callbacks operating on a :class:`GeoRefApp`."""

    AOI_OUTLINE_COLOR = "#2c7bb6"
    AOI_FILL_COLOR = "#abd9e9"
    AOI_STIPPLE_PATTERN = "gray12"

    def __init__(self, controller):
        self.controller = controller
        self._open_file_active = False
        self._aoi_f2_binding_set = False
        self._aoi_rect_anchor_point = None

    @property
    def callbacks(self):
        controller = self.controller
        return {
            "open_file": self.open_file,
            "save_as_tiff": self.save_as_tiff,
            "publish_web_tile_layer": self.publish_web_tile_layer,
            "export_world_file": self.export_world_file,
            "export_vector_features": self.export_vector_features,
            "sign_out_arcgis": self.sign_out_arcgis,
            "zoom_full_extent": self.zoom_full_extent,
            "zoom_1_1": self.zoom_1_1,
            "zoom_in": self.zoom_in,
            "zoom_out": self.zoom_out,
            "define_ground_control_point": self.define_ground_control_point,
            "select_identify_tool": self.select_identify_tool,
            "draw_area_of_interest": self.draw_area_of_interest,
            "draw_area_of_interest_rectangular": self.draw_area_of_interest_rectangular,
            "draw_area_of_interest_orthogonal": self.draw_area_of_interest_orthogonal,
            "draw_area_of_interest_from_extent": self.draw_area_of_interest_from_extent,
            "set_scale": self.set_scale,
            "set_projection": self.set_projection,
            "save_georef_info": self.save_georef_info,
            "load_georef_info": self.load_georef_info,
            "toggle_center_crosshair": self.toggle_center_crosshair,
            "load_file_name_schema": self.load_file_name_schema,
            "clear_file_name_schema": self.clear_file_name_schema,
            "configure_output_file_names": self.configure_output_file_names,
            "exit": controller.quit,
            "define_ground_control_azimuth": self.define_ground_control_azimuth,
            "toggle_gcp_table": controller.toggle_gcp_table,
        }

    def _parse_coordinate_input(self, coord_text, axis_label):
        cleaned = coord_text.strip()
        if not cleaned:
            raise ValueError("Coordinate value is required.")
        direction_tokens = ("N", "S", "E", "W")
        has_direction_token = any(token in cleaned.upper() for token in direction_tokens)
        has_dms_symbol = any(symbol in cleaned for symbol in ("°", "'", "\"", ":"))
        numeric_chunks = cleaned.replace("°", " ").replace("'", " ").replace("\"", " ").replace(":", " ").split()
        dms_numeric_parts = [part for part in numeric_chunks if part.upper() not in direction_tokens]
        looks_like_space_delimited_dms = (" " in cleaned) and len(dms_numeric_parts) >= 3
        if has_direction_token or has_dms_symbol or looks_like_space_delimited_dms:
            default_direction = None
            if axis_label.lower().startswith("y"):
                default_direction = "N"
            elif axis_label.lower().startswith("x"):
                default_direction = "W"
            try:
                return convert_dms_to_dd(cleaned, default_direction=default_direction)
            except Exception as exc:
                print(f"DMS parsing failed for '{cleaned}': {exc}")
        try:
            return float(cleaned)
        except ValueError as exc:
            raise ValueError(f"Could not parse coordinate value '{coord_text}'.") from exc

    def _get_map_units_per_pixel(self):
        controller = self.controller
        map_units_per_pixel = getattr(controller, "map_units_per_pixel", None)
        if map_units_per_pixel is None and getattr(controller, "Dm_scale", None) is not None:
            if len(controller.scale_line_points) >= 2:
                dx_scale = controller.scale_line_points[1][0] - controller.scale_line_points[0][0]
                dy_scale = controller.scale_line_points[1][1] - controller.scale_line_points[0][1]
                pixel_distance = math.hypot(dx_scale, dy_scale)
                if pixel_distance > 0:
                    map_units_per_pixel = controller.Dm_scale / pixel_distance
                    controller.map_units_per_pixel = map_units_per_pixel
        return map_units_per_pixel

    def open_file(self):
        controller = self.controller
        if self._open_file_active:
            return
        filetypes = [("Image files", "*.tif *.tiff *.png *.jpg *.jpeg *.pdf")]
        file_path = filedialog.askopenfilename(title="Open file", filetypes=filetypes)
        if not file_path:
            return
        self._open_file_active = True
        controller.show_progress("SimpleGeorefGUI", "Loading image...")
        prev_temp_image = getattr(controller, "_temp_pdf_image", None)

        def worker():
            try:
                result = self._load_image_source(file_path)
                result["prev_temp_image"] = prev_temp_image
                controller.after(0, lambda: self._apply_loaded_image(result))
            except Exception as exc:
                error_result = {
                    "error": exc,
                    "new_temp_image": None,
                    "prev_temp_image": prev_temp_image,
                }
                controller.after(0, lambda: self._apply_loaded_image(error_result))

        threading.Thread(target=worker, daemon=True).start()

    def _load_image_source(self, file_path):
        display_name = os.path.basename(file_path) or file_path
        filename = file_path
        ext = os.path.splitext(file_path)[1].lower()
        new_temp_image = None
        if ext == ".pdf":
            if pymupdf is None:
                raise RuntimeError("PDF support requires the PyMuPDF library.")
            new_temp_image = self._convert_pdf_to_png(file_path)
            filename = new_temp_image
        return {
            "display_name": display_name,
            "filename": filename,
            "new_temp_image": new_temp_image,
        }

    def _convert_pdf_to_png(self, file_path):
        with pymupdf.open(file_path) as pdf_doc:
            if pdf_doc.page_count == 0:
                raise ValueError("PDF has no pages")
            page = pdf_doc[0]
            zoom_matrix = pymupdf.Matrix(2.0, 2.0)
            pix = page.get_pixmap(matrix=zoom_matrix, alpha=True)
        if pix.n == 1:
            image_mode = "L"
        elif pix.n == 2:
            image_mode = "LA"
        elif pix.n == 3:
            image_mode = "RGB"
        elif pix.n == 4:
            image_mode = "RGBA" if pix.alpha else "CMYK"
        else:
            raise ValueError(f"Unsupported PDF color components: {pix.n}")
        pil_image = Image.frombytes(
            image_mode,
            (pix.width, pix.height),
            pix.samples
        )
        if image_mode == "CMYK":
            pil_image = pil_image.convert("RGB")
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                pil_image.save(tmp, format="PNG")
                temp_filename = tmp.name
        finally:
            pil_image.close()
        return temp_filename

    def _apply_loaded_image(self, result):
        controller = self.controller
        try:
            error = result.get("error")
            new_temp_image = result.get("new_temp_image")
            prev_temp_image = result.get("prev_temp_image")
            if error:
                if new_temp_image:
                    self._safe_remove(new_temp_image)
                error_message = str(error) if str(error) else repr(error)
                if isinstance(error, RuntimeError):
                    messagebox.showerror("Error", error_message)
                else:
                    messagebox.showerror("Error", f"Cannot open image:\r\n{error_message}")
                return

            filename = result["filename"]
            display_name = result["display_name"]

            if controller.zoom_widget:
                try:
                    controller.zoom_widget.destroy()
                except Exception:
                    pass
                controller.zoom_widget = None
                controller._canvas_cursor_events_bound = False
                controller._pointer_inside_canvas = False

            progress_pump = None
            if getattr(controller, "progress_dialog", None):
                def _pump():
                    try:
                        controller.progress_dialog.update()
                    except Exception:
                        pass

                progress_pump = _pump

            try:
                zoom_widget = ZoomPanCanvas(
                    controller.main_frame,
                    filename,
                    progress_callback=progress_pump,
                )
                controller.zoom_widget = zoom_widget
                zoom_widget.app_ref = controller
                zoom_widget.grid(row=1, column=0, sticky="nsew")
                controller.current_image_path = filename
                controller.current_image_display_name = display_name
                controller.reset_gcp_table()
                controller.area_of_interest_points = []
                controller.area_of_interest_map_coords = []
                controller.area_of_interest_preview_item = None
                controller.area_of_interest_shape_item = None
                controller.azimuth_reference = None
                controller.azimuth_line_points = []
                controller.azimuth_preview_item = None
                controller.azimuth_type = None
                controller.azimuth_inputs = None
                controller.scale_line_points = []
                controller.scale_preview_item = None
                controller.gcp_source_marker_items = []
                controller.gcp_target_marker_items = []
                controller.i_sb0 = None
                controller.j_sb0 = None
                controller.i_sb1 = None
                controller.j_sb1 = None
                controller.Dm_scale = None
                controller.scale_value = None
                controller.map_units_per_pixel = None
                controller.georef_mode = "standard"
                controller.projection_value = None
                controller.projection_units = None
                controller.projection_epsg = None
                controller.gcp_input_epsg_memory = None
                controller.reset_georef_inputs()
                controller.update_window_title()
                controller.generate_thumbnail(filename)
                zoom_widget.set_left_click_handler(self.on_left_click)
                zoom_widget.set_status_label(controller.status_label)
                zoom_widget.set_crosshair_leg_length(controller.center_crosshair_leg_length)
                zoom_widget.set_crosshair_enabled(controller.center_crosshair_var.get())
                controller._attach_canvas_cursor_events()
                controller.set_message_text("Click the image to report pixel coordinates.")
                controller.update_info_label()
                controller.after(100, self.zoom_full_extent)
                controller._temp_pdf_image = new_temp_image
                controller.set_instruction_text("Click the image to report pixel coordinates.")
                controller._click_mode = "identify"
                controller.set_active_tool_button("Identify")
                if prev_temp_image and prev_temp_image != new_temp_image:
                    self._safe_remove(prev_temp_image)
            except Exception as exc:
                if new_temp_image:
                    self._safe_remove(new_temp_image)
                messagebox.showerror("Error", f"Cannot open image:\r\n{exc}")
        finally:
            controller.hide_progress()
            self._open_file_active = False

    @staticmethod
    def _safe_remove(path):
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    def zoom_full_extent(self):
        controller = self.controller
        if not controller.zoom_widget:
            return
        z = controller.zoom_widget
        canvas = z.canvas
        canvas.update_idletasks()
        cw = canvas.winfo_width()
        ch = canvas.winfo_height()
        if cw <= 1 or ch <= 1:
            return

        desired_imscale = min(cw / float(z.imwidth), ch / float(z.imheight))
        if desired_imscale <= 0:
            return

        z.min_imscale = min(desired_imscale, z.max_imscale if z.max_imscale else desired_imscale)
        target_imscale = z._clamp_imscale(desired_imscale)
        if z.imscale == 0:
            z.imscale = 1.0
        factor = target_imscale / float(z.imscale)

        cx = canvas.canvasx(cw / 2.0)
        cy = canvas.canvasy(ch / 2.0)

        canvas.scale('all', cx, cy, factor, factor)
        z.imscale = target_imscale

        k = z.imscale * z._ZoomPanCanvas__ratio
        z._ZoomPanCanvas__curr_img = min((-1) * int(math.log(k, z._ZoomPanCanvas__reduction)),
                                         len(z._ZoomPanCanvas__pyramid) - 1)
        z._ZoomPanCanvas__scale = k * math.pow(z._ZoomPanCanvas__reduction,
                                               max(0, z._ZoomPanCanvas__curr_img))

        disp_w = z.imwidth * z.imscale
        disp_h = z.imheight * z.imscale
        x0 = cx - disp_w / 2.0
        y0 = cy - disp_h / 2.0
        canvas.coords(z.container, x0, y0, x0 + disp_w, y0 + disp_h)

        z._ZoomPanCanvas__show_image()
        z._update_status_label()
        controller.update_thumbnail_viewport()
        self._refresh_overlay_graphics()

    def zoom_1_1(self):
        controller = self.controller
        if controller.zoom_widget:
            controller.zoom_widget._reset_zoom()
            self._refresh_overlay_graphics()

    def zoom_in(self):
        controller = self.controller
        if controller.zoom_widget:
            controller.zoom_widget.zoom_at_canvas_center(1.1)
            controller.zoom_widget._update_status_label()

    def zoom_out(self):
        controller = self.controller
        if controller.zoom_widget:
            controller.zoom_widget.zoom_at_canvas_center(0.9)
            controller.zoom_widget._update_status_label()

    def _refresh_overlay_graphics(self):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget:
            return
        if len(getattr(controller, "area_of_interest_points", [])) >= 3:
            self._update_area_of_interest_shape()
            if getattr(controller, "_click_mode", None) == "area_of_interest":
                self._update_area_of_interest_preview()
            elif getattr(controller, "_click_mode", None) == "area_of_interest_rectangular":
                self._update_area_of_interest_rectangular_preview()
            elif getattr(controller, "_click_mode", None) == "area_of_interest_orthogonal":
                self._update_area_of_interest_orthogonal_preview()
        azimuth_points = getattr(controller, "azimuth_line_points", [])
        if len(azimuth_points) >= 2:
            start_canvas = zoom_widget.image_to_canvas_coords(*azimuth_points[0])
            end_canvas = zoom_widget.image_to_canvas_coords(*azimuth_points[1])
            self._update_azimuth_preview(start_canvas, end_canvas)
        scale_points = getattr(controller, "scale_line_points", [])
        if len(scale_points) >= 2:
            start_canvas = zoom_widget.image_to_canvas_coords(*scale_points[0])
            end_canvas = zoom_widget.image_to_canvas_coords(*scale_points[1])
            self._update_scale_preview(start_canvas, end_canvas)
        self._update_gcp_marker_overlays()

    def _clear_gcp_marker_overlays(self):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget:
            controller.gcp_source_marker_items = []
            controller.gcp_target_marker_items = []
            return

        canvas = zoom_widget.canvas
        for marker_item in getattr(controller, "gcp_source_marker_items", []):
            try:
                canvas.delete(marker_item)
            except Exception:
                pass
        for marker_item in getattr(controller, "gcp_target_marker_items", []):
            try:
                canvas.delete(marker_item)
            except Exception:
                pass
        controller.gcp_source_marker_items = []
        controller.gcp_target_marker_items = []

    def _draw_gcp_markers(self, marker_photo, pixel_coordinates, marker_tag):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget:
            return []

        canvas = zoom_widget.canvas
        marker_items = []
        for pixel_x, pixel_y in pixel_coordinates:
            canvas_x, canvas_y = zoom_widget.image_to_canvas_coords(pixel_x, pixel_y)
            marker_item = canvas.create_image(
                canvas_x,
                canvas_y,
                image=marker_photo,
                anchor="center",
                tags=("gcp_marker", marker_tag),
            )
            marker_items.append(marker_item)
            canvas.tag_raise(marker_item)
        return marker_items

    def _collect_gcp_marker_coordinates(self):
        controller = self.controller
        source_pixels = []
        target_pixels = []

        gcp_rows = []
        if getattr(controller, "gcp_table_panel", None):
            gcp_rows = controller.gcp_table_panel.get_all_gcps()

        show_target_markers = getattr(controller, "georef_solution_method", None) != "synthetic"
        for gcp in gcp_rows:
            image_pixel = (float(gcp["image_i"]), float(gcp["image_j"]))
            source_pixels.append(image_pixel)
            if not show_target_markers:
                continue
            predicted_pixel = controller.predict_pixel_coordinates(gcp["map_x"], gcp["map_y"])
            if not predicted_pixel:
                continue
            predicted_x = max(0.0, min(controller.zoom_widget.imwidth - 1, float(predicted_pixel[0])))
            predicted_y = max(0.0, min(controller.zoom_widget.imheight - 1, float(predicted_pixel[1])))
            target_pixels.append((predicted_x, predicted_y))

        return source_pixels, target_pixels

    def _update_gcp_marker_overlays(self):
        controller = self.controller
        if not getattr(controller, "zoom_widget", None):
            return
        try:
            controller.ensure_gcp_marker_images()
        except Exception:
            return

        self._clear_gcp_marker_overlays()
        source_pixels, target_pixels = self._collect_gcp_marker_coordinates()
        controller.gcp_source_marker_items = self._draw_gcp_markers(
            controller.gcp_source_marker_photo,
            source_pixels,
            "gcp_marker_source",
        )
        controller.gcp_target_marker_items = self._draw_gcp_markers(
            controller.gcp_target_marker_photo,
            target_pixels,
            "gcp_marker_target",
        )

    def toggle_center_crosshair(self):
        controller = self.controller
        if not controller.zoom_widget:
            return
        controller.zoom_widget.set_crosshair_leg_length(controller.center_crosshair_leg_length)
        controller.zoom_widget.set_crosshair_enabled(controller.center_crosshair_var.get())

    def set_scale(self):
        controller = self.controller
        if not controller.zoom_widget:
            messagebox.showerror("Error", "Open an image first.")
            return
        controller.scale_line_points = []
        self._clear_scale_preview()
        controller._click_mode = "measure_scale"
        controller.set_canvas_cursor('crosshair')
        controller.set_active_tool_button("Measure Image Scale")
        controller.set_instruction_text("Click two points on the map representing a scale unit")
        controller.set_message_text("Scale measurement tool active. Click the first point on the scale bar.")
        if controller.zoom_widget:
            controller.zoom_widget.set_motion_handler(self._on_measure_scale_motion)
            controller.zoom_widget.set_double_click_handler(None)

    def set_projection(self):
        controller = self.controller
        dialog_result = ProjectionDialog.prompt(
            controller,
            INPUT_EPSG_OPTIONS,
            initial_epsg_code=getattr(controller, "projection_epsg", None),
            initial_projection_name=getattr(controller, "projection_value", None),
            initial_projection_units=getattr(controller, "projection_units", None),
        )
        if dialog_result is None:
            return

        current_projection_epsg = getattr(controller, "projection_epsg", None)

        next_projection_epsg = None
        next_projection_name = None
        next_projection_units = None
        if not dialog_result.get("clear"):
            crs_input = dialog_result.get("epsg", "").strip()
            if crs_input:
                try:
                    crs_name, crs_unit = epsg_pyproj(crs_input)
                    next_projection_epsg = crs_input
                    next_projection_name = dialog_result.get("name") or crs_name
                    next_projection_units = dialog_result.get("units") or crs_unit
                except Exception as exc:
                    messagebox.showerror("Invalid projection", f"Could not set projection: {exc}")
                    return

        normalized_current_epsg = str(current_projection_epsg).strip() if current_projection_epsg is not None else None
        normalized_next_epsg = str(next_projection_epsg).strip() if next_projection_epsg is not None else None
        projection_changed = normalized_current_epsg != normalized_next_epsg
        existing_gcp_count = len(controller.gcp_table_panel.get_all_gcps()) if controller.gcp_table_panel else 0
        if projection_changed and existing_gcp_count > 0:
            should_clear_georef_info = messagebox.askyesno(
                "Change Projection",
                "Changing the projection will clear the current georeferencing control points and solution data (existing AOI will be preserved)."
                "\n\nDo you want to continue?",
            )
            if not should_clear_georef_info:
                return
            controller.reset_gcp_table()
            self._clear_gcp_marker_overlays()

        controller.projection_value = next_projection_name
        controller.projection_units = next_projection_units
        controller.projection_epsg = next_projection_epsg
        if projection_changed:
            controller.gcp_input_epsg_memory = None
        controller.update_info_label()
        controller.update_gcp_table_units()

    def select_identify_tool(self):
        controller = self.controller
        self._unbind_area_of_interest_finish_controls()
        self._aoi_rect_anchor_point = None
        controller._click_mode = "identify"
        controller.set_canvas_cursor("arrow")
        controller.set_active_tool_button("Identify")
        controller.set_instruction_text("Click the image to report pixel coordinates.")
        if controller.zoom_widget:
            controller.zoom_widget.set_motion_handler(None)
        status_text = "Open an image to begin georeferencing" if not controller.zoom_widget else "Click the image to report pixel coordinates."
        controller.set_message_text(status_text)

    def on_left_click(self, event):
        controller = self.controller
        if not controller.zoom_widget:
            return
        mode = getattr(controller, "_click_mode", "identify")
        if mode == "ground_control_point":
            self.add_ground_control_point(event)
        elif mode == "area_of_interest":
            self.add_area_of_interest_point(event)
        elif mode == "area_of_interest_rectangular":
            self.add_area_of_interest_rectangular_point(event)
        elif mode == "area_of_interest_orthogonal":
            self.add_area_of_interest_orthogonal_point(event)
        elif mode == "ground_control_azimuth":
            self.start_ground_control_azimuth(event)
        elif mode == "azimuth_draw_reference_origin":
            self._capture_reference_origin_line(event)
        elif mode == "azimuth_draw_new_origin":
            self._capture_new_origin_line(event)
        elif mode == "measure_scale":
            self.add_scale_point(event)
        else:
            controller.set_canvas_cursor('arrow')
            px, py = controller.zoom_widget.canvas_to_image_coords(event.x, event.y)
            predicted = controller.predict_map_coordinates(px, py)
            if predicted:
                controller.set_message_text(
                    f"Pixel: ({px}, {py})\nMap: ({predicted[0]:.3f}, {predicted[1]:.3f})"
                )
            else:
                controller.set_message_text(f"Pixel: ({px}, {py})")

    def add_scale_point(self, event):
        controller = self.controller
        zoom_widget = controller.zoom_widget
        if not zoom_widget or getattr(controller, "_click_mode", None) != "measure_scale":
            return
        pixel_x, pixel_y = zoom_widget.canvas_to_image_coords(event.x, event.y)
        controller.scale_line_points.append((pixel_x, pixel_y))
        if len(controller.scale_line_points) == 1:
            controller.set_message_text(
                "First point recorded. Click the second point on the scale bar to finish."
            )
            self._on_measure_scale_motion(event)
            return

        controller.scale_line_points = controller.scale_line_points[:2]
        start_canvas = zoom_widget.image_to_canvas_coords(*controller.scale_line_points[0])
        end_canvas = zoom_widget.image_to_canvas_coords(*controller.scale_line_points[1])
        self._update_scale_preview(start_canvas, end_canvas)
        self._complete_scale_measurement()

    def define_ground_control_point(self):
        controller = self.controller
        if not controller.zoom_widget:
            messagebox.showerror("Error", "Open an image first.")
            return
        if getattr(controller, "georef_mode", None) == "synthetic":
            keep_point = None
            if getattr(controller, "synthetic_control_points", None):
                img_pt = controller.synthetic_control_points.get("P1_img")
                map_pt = controller.synthetic_control_points.get("P1_map")
                if img_pt and map_pt:
                    keep_point = (img_pt, map_pt)
            elif getattr(controller, "azimuth_reference", None):
                keep_point = (
                    controller.azimuth_reference.get("pixel"),
                    controller.azimuth_reference.get("map"),
                )
            confirm_switch = messagebox.askyesno(
                "Switch to Standard GCPs",
                (
                    "Switching to the standard GCP method will keep only the initial control point and "
                    "remove synthetic control points, azimuth graphics/data, and scale graphics/data. Continue?"
                ),
            )
            if not confirm_switch:
                return
            controller.reset_gcp_table()
            controller.georef_mode = "standard"
            controller._update_gcp_method_label(controller.georef_solution_method)
            self._clear_synthetic_georef_artifacts()
            if keep_point and keep_point[0] and keep_point[1]:
                controller.add_reference_point(
                    keep_point[0][0], keep_point[0][1], keep_point[1][0], keep_point[1][1]
                )
        if not getattr(controller, "projection_epsg", None):
            messagebox.showerror("Projection Required", "Set a projection before adding reference points.")
            return
        controller._click_mode = "ground_control_point"
        self._clear_gcp_marker_overlays()
        self._update_gcp_marker_overlays()
        controller.set_canvas_cursor('crosshair')
        controller.set_active_tool_button("Add Ground Control Point")
        controller.set_instruction_text(
            "Click the image to add reference points; enter map coordinates for each point."
        )
        controller.set_message_text("Reference point tool active. Click the image to add points.")

    def add_ground_control_point(self, event):
        controller = self.controller
        if not getattr(controller, "projection_epsg", None):
            messagebox.showerror("Error", "Set a projection before adding reference points.")
            self.select_identify_tool()
            return
        pixel_x, pixel_y = controller.zoom_widget.canvas_to_image_coords(event.x, event.y)
        dialog = ReferencePointDialog(
            controller,
            INPUT_EPSG_OPTIONS,
            initial_epsg_code=getattr(controller, "gcp_input_epsg_memory", None),
        )
        if not getattr(dialog, "result", None):
            return
        controller.gcp_input_epsg_memory = dialog.result.get("epsg")

        try:
            input_x = self._parse_coordinate_input(dialog.result["x"], axis_label="x")
            input_y = self._parse_coordinate_input(dialog.result["y"], axis_label="y")
        except ValueError as exc:
            messagebox.showerror("Error", str(exc))
            return

        input_epsg = dialog.result["epsg"]
        target_epsg = controller.projection_epsg
        try:
            print(
                f"\nTransforming input coordinates ({input_x}, {input_y}) from EPSG:{input_epsg} "
                f"to EPSG:{target_epsg}"
            )
            map_x, map_y = coord_transform(input_epsg, target_epsg, input_x, input_y)
            if map_x is None or map_y is None:
                raise ValueError("Coordinate transform returned no result")
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to transform coordinates: {exc}")
            return

        controller.add_reference_point(pixel_x, pixel_y, map_x, map_y)
        self._update_gcp_marker_overlays()
        print(
            f"Stored reference point: pixel ({pixel_x}, {pixel_y}) → map ({map_x}, {map_y}) "
            f"using EPSG {input_epsg} → {target_epsg}"
        )
        controller.set_message_text(
            (
                f"Added reference point:\npixel ({pixel_x}, {pixel_y}) → map ({map_x}, {map_y}). "
                "\r\nClick another location to continue or choose a different tool."
            )
        )
        controller.update_info_label()

    def define_ground_control_azimuth(self):
        controller = self.controller
        if not controller.zoom_widget:
            messagebox.showerror("Error", "Open an image first.")
            return
        existing_gcps = []
        if getattr(controller, "gcp_table_panel", None):
            existing_gcps = controller.gcp_table_panel.get_all_gcps()
        if existing_gcps:
            confirm = messagebox.askyesno(
                "Switch to Synthetic Method",
                (
                    "Using the synthetic method will remove all existing ground control points. "
                    "Do you want to continue?"
                ),
            )
            if not confirm:
                return
            controller.reset_gcp_table()
        if not getattr(controller, "projection_epsg", None):
            messagebox.showerror("Projection Required", "Set a projection before using the azimuth tool.")
            return
        map_units_per_pixel = self._get_map_units_per_pixel()
        if not map_units_per_pixel or map_units_per_pixel <= 0:
            messagebox.showerror("Scale Required", "Measure the map scale first to compute map units per pixel.")
            controller.set_message_text("Use the Measure Scale tool before defining a GCP with azimuth.")
            return
        controller.georef_mode = "synthetic"
        controller._update_gcp_method_label(controller.georef_solution_method)
        controller._click_mode = "ground_control_azimuth"
        controller.set_canvas_cursor('crosshair')
        controller.set_active_tool_button("Single GCP-Azimuth")
        controller.azimuth_line_points = []
        controller.azimuth_reference = None
        controller.azimuth_type = None
        controller.azimuth_inputs = None
        self._clear_azimuth_preview()
        controller.set_instruction_text(
            "Click a ground control point, enter map coordinates, then choose how to draw the azimuth line."
        )
        controller.set_message_text(
            "Ground control/azimuth tool active. Click the image to pick the control point."
        )

    def start_ground_control_azimuth(self, event):
        controller = self.controller
        if not getattr(controller, "projection_epsg", None):
            messagebox.showerror("Error", "Set a projection before using the azimuth tool.")
            self.select_identify_tool()
            return
        if not self._get_map_units_per_pixel():
            messagebox.showerror("Scale Required", "Measure the map scale first to compute map units per pixel.")
            controller.set_message_text("Use the Measure Scale tool before defining a GCP with azimuth.")
            self.select_identify_tool()
            return
        pixel_x, pixel_y = controller.zoom_widget.canvas_to_image_coords(event.x, event.y)
        dialog = AzimuthReferencePointDialog(
            controller,
            INPUT_EPSG_OPTIONS,
            initial_epsg_code=getattr(controller, "gcp_input_epsg_memory", None),
        )
        if not getattr(dialog, "result", None):
            controller.set_message_text("Azimuth input canceled. Click the image to choose a control point.")
            return
        controller.gcp_input_epsg_memory = dialog.result.get("epsg")

        try:
            input_x = self._parse_coordinate_input(dialog.result["x"], axis_label="x")
            input_y = self._parse_coordinate_input(dialog.result["y"], axis_label="y")
        except ValueError as exc:
            messagebox.showerror("Error", str(exc))
            return

        input_epsg = dialog.result.get("epsg")
        target_epsg = controller.projection_epsg
        try:
            map_x, map_y = coord_transform(input_epsg, target_epsg, input_x, input_y)
            if map_x is None or map_y is None:
                raise ValueError("Coordinate transform returned no result")
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to transform coordinates: {exc}")
            return

        controller.azimuth_reference = {
            "pixel": (pixel_x, pixel_y),
            "map": (map_x, map_y),
            "input_epsg": input_epsg,
        }
        controller.azimuth_line_points = []
        controller.azimuth_type = None
        action = dialog.result.get("action")
        if action == "reference_origin":
            controller.azimuth_line_points.append((pixel_x, pixel_y))
            controller._click_mode = "azimuth_draw_reference_origin"
            controller.zoom_widget.set_motion_handler(self._on_azimuth_motion)
            controller.set_instruction_text("Click once to place the azimuth end point.")
            controller.set_message_text(
                "Reference point stored. Click once more to finish the azimuth line from the control point."
            )
        elif action == "new_origin":
            controller._click_mode = "azimuth_draw_new_origin"
            controller.zoom_widget.set_motion_handler(None)
            controller.set_instruction_text("Click a new origin, then click to end the azimuth line.")
            controller.set_message_text("Reference point stored. Click a new origin, then click an endpoint.")
        else:
            controller.set_message_text("Azimuth input canceled. Click the image to choose a control point.")
            controller._click_mode = "ground_control_azimuth"

    def _capture_reference_origin_line(self, event):
        controller = self.controller
        if not controller.azimuth_line_points:
            return
        end_px, end_py = controller.zoom_widget.canvas_to_image_coords(event.x, event.y)
        controller.azimuth_line_points = [controller.azimuth_line_points[0], (end_px, end_py)]
        self._finalize_azimuth_line()

    def _capture_new_origin_line(self, event):
        controller = self.controller
        click_point = controller.zoom_widget.canvas_to_image_coords(event.x, event.y)
        if not controller.azimuth_line_points:
            controller.azimuth_line_points.append(click_point)
            controller.zoom_widget.set_motion_handler(self._on_azimuth_motion)
            controller.set_instruction_text("Click to place the azimuth end point.")
            controller.set_message_text("Azimuth origin set. Click the endpoint to finish.")
            return
        controller.azimuth_line_points = [controller.azimuth_line_points[0], click_point]
        self._finalize_azimuth_line()

    def _finalize_azimuth_line(self):
        controller = self.controller
        controller.zoom_widget.set_motion_handler(None)
        if len(controller.azimuth_line_points) < 2:
            return
        start_canvas = controller.zoom_widget.image_to_canvas_coords(*controller.azimuth_line_points[0])
        end_canvas = controller.zoom_widget.image_to_canvas_coords(*controller.azimuth_line_points[1])
        self._update_azimuth_preview(start_canvas, end_canvas)
        az_type = self._prompt_azimuth_orientation()
        if not az_type:
            self._clear_azimuth_preview()
            controller.azimuth_line_points = []
            controller.set_message_text("Azimuth orientation selection canceled. Click the image to start again.")
            controller._click_mode = "ground_control_azimuth"
            return
        controller.azimuth_type = az_type
        self._store_azimuth_inputs()
        controller._click_mode = "ground_control_azimuth"
        controller.set_instruction_text(
            "Ground control/azimuth recorded. Click another point to update or switch tools."
        )
        controller.set_message_text(
            (
                f"Stored azimuth line ({az_type.title()}) from {controller.azimuth_line_points[0]} "
                f"to {controller.azimuth_line_points[1]}."
            )
        )

    def _prompt_azimuth_orientation(self):
        dialog = AzimuthOrientationDialog(self.controller)
        return getattr(dialog, "result", None)

    def _store_azimuth_inputs(self):
        controller = self.controller
        reference = getattr(controller, "azimuth_reference", None)
        if not reference or len(controller.azimuth_line_points) < 2 or not controller.azimuth_type:
            return
        controller.azimuth_inputs = {
            "i1": reference["pixel"][0],
            "j1": reference["pixel"][1],
            "X1": reference["map"][0],
            "Y1": reference["map"][1],
            "i_az0": controller.azimuth_line_points[0][0],
            "j_az0": controller.azimuth_line_points[0][1],
            "i_az1": controller.azimuth_line_points[1][0],
            "j_az1": controller.azimuth_line_points[1][1],
            "az_type": controller.azimuth_type,
        }
        controller.update_georef_inputs()

    def _validate_area_of_interest_requirements(self):
        controller = self.controller
        if not controller.zoom_widget:
            messagebox.showerror("Error", "Open an image before defining an area of interest.")
            return False
        has_standard_gcps = len(controller.ref_points) >= 3
        has_synthetic = (
            getattr(controller, "georef_mode", None) == "synthetic"
            and getattr(controller, "synthetic_control_points", None) is not None
        )
        if not has_standard_gcps and not has_synthetic:
            messagebox.showerror(
                "Error",
                "Define at least three reference points or compute a synthetic solution before drawing an area of interest.",
            )
            return False
        if controller.affine_matrix is None or controller.translation_vector is None:
            controller.update_georef_inputs()
            if controller.affine_matrix is None or controller.translation_vector is None:
                messagebox.showerror("Error", "A valid georeferencing solution is required to define an area of interest.")
                return False
        return True

    def _has_valid_georeferencing_solution(self):
        controller = self.controller
        if not controller.zoom_widget:
            return False
        has_standard_gcps = len(controller.ref_points) >= 3
        synthetic_ctr = getattr(controller, "synthetic_control_points", None)
        has_synthetic = synthetic_ctr is not None and all(
            synthetic_ctr.get(key) for key in ("P1_img", "P2_img", "P3_img", "P1_map", "P2_map", "P3_map")
        )
        if not has_standard_gcps and not has_synthetic:
            return False
        if controller.affine_matrix is None or controller.translation_vector is None:
            controller.update_georef_inputs()
        if controller.affine_matrix is None or controller.translation_vector is None:
            return False
        return True

    def _has_projection_epsg(self):
        projection_epsg = getattr(self.controller, "projection_epsg", None)
        if projection_epsg is None:
            return False
        return str(projection_epsg).strip() != ""

    def _validate_worldfile_requirements(self):
        controller = self.controller
        if not controller.zoom_widget:
            messagebox.showerror("Export World File", "Open an image before exporting a world file.")
            return False
        has_standard_gcps = len(controller.ref_points) >= 3
        synthetic_ctr = getattr(controller, "synthetic_control_points", None)
        has_synthetic = synthetic_ctr is not None and all(
            synthetic_ctr.get(key) for key in ("P1_img", "P2_img", "P3_img", "P1_map", "P2_map", "P3_map")
        )
        if not has_standard_gcps and not has_synthetic:
            messagebox.showerror(
                "Export World File",
                "Define at least three ground control points or compute a synthetic solution before exporting.",
            )
            return False
        if controller.affine_matrix is None or controller.translation_vector is None:
            controller.update_georef_inputs()
        if controller.affine_matrix is None or controller.translation_vector is None:
            messagebox.showerror("Export World File", "A valid georeferencing solution is required for export.")
            return False
        return True

    def _resolve_worldfile_extension(self, display_name, current_path):
        reference_name = display_name or (os.path.basename(current_path) if current_path else "")
        extension = os.path.splitext(reference_name)[1].lower().lstrip(".")
        extension_map = {
            "gif": "gfw",
            "jpg": "jgw",
            "jpeg": "jgw",
            "jp2": "j2w",
            "png": "pgw",
            "tif": "tfw",
            "tiff": "tfw",
            "pdf": "tfw",
        }
        return extension_map.get(extension, "wld")

    def _build_worldfile_initial_name(self, display_name, current_path, worldfile_extension):
        reference_name = display_name or (os.path.basename(current_path) if current_path else "georef_image")
        base_name = os.path.splitext(reference_name)[0] or "georef_image"
        return f"{base_name}.{worldfile_extension}"

    def _build_tiff_worldfile_output_path(self, tiff_filename):
        tiff_basename, _ext = os.path.splitext(tiff_filename)
        return f"{tiff_basename}.tfw"

    def _build_geotiff_tiffinfo(self):
        controller = self.controller
        epsg_code = int(str(controller.projection_epsg).strip())

        from pyproj import CRS

        crs = CRS.from_user_input(epsg_code)
        if crs.is_projected:
            model_type_key = 1
            coordinate_system_key = 3072
        elif crs.is_geographic:
            model_type_key = 2
            coordinate_system_key = 2048
        else:
            raise ValueError(f"Unsupported CRS type for GeoTIFF export: {crs.type_name}")

        a1, a2 = float(controller.affine_matrix[0, 0]), float(controller.affine_matrix[0, 1])
        b1, b2 = float(controller.affine_matrix[1, 0]), float(controller.affine_matrix[1, 1])
        a0, b0 = float(controller.translation_vector[0]), float(controller.translation_vector[1])

        model_transformation_tag = (
            a1, a2, 0.0, a0,
            b1, b2, 0.0, b0,
            0.0, 0.0, 1.0, 0.0,
            0.0, 0.0, 0.0, 1.0,
        )

        geokeys = [
            (1024, 0, 1, model_type_key),
            (1025, 0, 1, 1),
            (coordinate_system_key, 0, 1, epsg_code),
        ]

        geokey_directory = [1, 1, 0, len(geokeys)]
        for geokey in geokeys:
            geokey_directory.extend(geokey)

        tiff_info = ImageFileDirectory_v2()
        tiff_info[34264] = model_transformation_tag  # ModelTransformationTag
        tiff_info[34735] = tuple(int(value) for value in geokey_directory)  # GeoKeyDirectoryTag
        return tiff_info

    def _write_georeferenced_tiff(self, output_path):
        """Write the current source image as a lossless RGBA GeoTIFF."""
        tiff_info = self._build_geotiff_tiffinfo()
        with Image.open(self.controller.current_image_path) as source_image:
            rgba_image = source_image.convert("RGBA")
            try:
                rgba_image.save(
                    output_path,
                    format="TIFF",
                    compression="tiff_lzw",
                    tiffinfo=tiff_info,
                )
            finally:
                rgba_image.close()
        return output_path

    def _prompt_export_existing_aoi(self):
        controller = self.controller
        if not getattr(controller, "area_of_interest_points", []):
            return True
        prompt = messagebox.askyesnocancel(
            "Area of Interest",
            "An area of interest already exists. Export it before creating a new one?",
        )
        if prompt is None:
            return False
        if prompt:
            return bool(self.export_vector_features())
        return True

    def _clear_area_of_interest_shape(self):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if zoom_widget and getattr(controller, "area_of_interest_shape_item", None):
            try:
                zoom_widget.canvas.delete(controller.area_of_interest_shape_item)
            except Exception:
                pass
        controller.area_of_interest_shape_item = None

    def _reset_area_of_interest_state(self):
        controller = self.controller
        self._clear_area_of_interest_preview()
        self._clear_area_of_interest_shape()
        self._aoi_rect_anchor_point = None
        controller.area_of_interest_points = []
        controller.area_of_interest_map_coords = []
        controller.update_area_of_interest_map_coords()
        controller.update_info_label()

    def _update_area_of_interest_shape(self):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget:
            return
        points = getattr(controller, "area_of_interest_points", [])
        if len(points) < 3:
            self._clear_area_of_interest_shape()
            return
        canvas_points = [zoom_widget.image_to_canvas_coords(px, py) for px, py in points]
        coords = []
        for pt in canvas_points:
            coords.extend(pt)
        canvas = zoom_widget.canvas
        shape_item = getattr(controller, "area_of_interest_shape_item", None)
        try:
            if shape_item and canvas.type(shape_item) == 'polygon':
                canvas.coords(shape_item, *coords)
                canvas.itemconfigure(
                    shape_item,
                    outline=self.AOI_OUTLINE_COLOR,
                    fill=self.AOI_FILL_COLOR,
                    stipple=self.AOI_STIPPLE_PATTERN,
                    width=2,
                )
            else:
                self._clear_area_of_interest_shape()
                controller.area_of_interest_shape_item = canvas.create_polygon(
                    *coords,
                    outline=self.AOI_OUTLINE_COLOR,
                    fill=self.AOI_FILL_COLOR,
                    stipple=self.AOI_STIPPLE_PATTERN,
                    width=2,
                    tags=('aoi-shape',),
                )
            if getattr(controller, "aoi_visibility_var", None) and not controller.aoi_visibility_var.get():
                canvas.itemconfigure(controller.area_of_interest_shape_item, state="hidden")
            else:
                canvas.itemconfigure(controller.area_of_interest_shape_item, state="normal")
            canvas.tag_raise(controller.area_of_interest_shape_item)
        except Exception:
            self._clear_area_of_interest_shape()

    def draw_area_of_interest(self):
        controller = self.controller
        if not self._validate_area_of_interest_requirements():
            return
        if not self._prompt_export_existing_aoi():
            return
        self._reset_area_of_interest_state()
        controller._click_mode = "area_of_interest"
        controller.set_canvas_cursor('crosshair')
        controller.set_active_tool_button("Draw AOI - Irregular")
        controller.set_instruction_text(
            "Click to add area of interest points; double-click or press F2 to finish."
        )
        controller.set_message_text(
            "Area of interest tool active. Click to add points; double-click or press F2 to finish."
        )
        self._bind_area_of_interest_finish_controls(
            motion_handler=self._on_area_of_interest_motion,
            double_click_handler=self.finish_area_of_interest,
            finish_handler=self.finish_area_of_interest,
        )
        controller.update_area_of_interest_map_coords()
        self._update_area_of_interest_preview()

    def draw_area_of_interest_rectangular(self):
        controller = self.controller
        if not self._validate_area_of_interest_requirements():
            return
        if not self._prompt_export_existing_aoi():
            return
        self._unbind_area_of_interest_finish_controls()
        self._reset_area_of_interest_state()
        controller._click_mode = "area_of_interest_rectangular"
        controller.set_canvas_cursor("crosshair")
        controller.set_active_tool_button("Draw AOI - Rectangle")
        controller.set_instruction_text("Click first corner, then click opposite corner to finish a rectangular AOI.")
        controller.set_message_text(
            "Rectangular AOI tool active. Click first corner, move cursor, then click opposite corner."
        )
        if controller.zoom_widget:
            controller.zoom_widget.set_motion_handler(self._on_area_of_interest_rectangular_motion)
            controller.zoom_widget.set_double_click_handler(None)

    def _build_rectangle_points(self, anchor_point, corner_point):
        x0, y0 = float(anchor_point[0]), float(anchor_point[1])
        x1, y1 = float(corner_point[0]), float(corner_point[1])
        return [
            (x0, y0),
            (x1, y0),
            (x1, y1),
            (x0, y1),
        ]

    def add_area_of_interest_rectangular_point(self, event):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget:
            return
        pixel_x, pixel_y = zoom_widget.canvas_to_image_coords(event.x, event.y)
        current_point = (float(pixel_x), float(pixel_y))
        if self._aoi_rect_anchor_point is None:
            self._aoi_rect_anchor_point = current_point
            controller.area_of_interest_points = [current_point]
            controller.set_message_text("First corner set. Click opposite corner to finish rectangle.")
            self._update_area_of_interest_rectangular_preview(event)
            return

        rectangle_points = self._build_rectangle_points(self._aoi_rect_anchor_point, current_point)
        if abs(rectangle_points[0][0] - rectangle_points[1][0]) < 1e-9 or abs(rectangle_points[0][1] - rectangle_points[3][1]) < 1e-9:
            messagebox.showerror("Area of Interest", "Rectangle corners must define a non-zero width and height.")
            return
        controller.area_of_interest_points = rectangle_points
        controller.update_area_of_interest_map_coords()
        self._aoi_rect_anchor_point = None
        self._clear_area_of_interest_preview()
        if controller.zoom_widget:
            controller.zoom_widget.set_motion_handler(None)
            controller.zoom_widget.set_double_click_handler(None)
        controller._click_mode = "identify"
        controller.set_canvas_cursor("arrow")
        controller.update_info_label()
        controller.set_active_tool_button("Identify")
        controller.set_instruction_text("Click the image to report pixel coordinates.")
        self._update_area_of_interest_shape()
        controller.set_message_text("Rectangular area of interest created. Identify tool active.")

    def _on_area_of_interest_rectangular_motion(self, event):
        self._update_area_of_interest_rectangular_preview(event)

    def _update_area_of_interest_rectangular_preview(self, event=None):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget or getattr(controller, "_click_mode", None) != "area_of_interest_rectangular":
            self._clear_area_of_interest_preview()
            return
        anchor_point = self._aoi_rect_anchor_point
        if anchor_point is None:
            self._clear_area_of_interest_preview()
            return
        if event is None:
            return
        cursor_point = zoom_widget.canvas_to_image_coords(event.x, event.y)
        preview_points = self._build_rectangle_points(anchor_point, cursor_point)
        self._draw_area_of_interest_preview_from_points(preview_points)

    def draw_area_of_interest_orthogonal(self):
        controller = self.controller
        if not self._validate_area_of_interest_requirements():
            return
        if not self._prompt_export_existing_aoi():
            return
        self._reset_area_of_interest_state()
        controller._click_mode = "area_of_interest_orthogonal"
        controller.set_canvas_cursor("crosshair")
        controller.set_active_tool_button("Draw AOI - Orthogonal")
        controller.set_instruction_text(
            "Click to add AOI points. After the first segment, each new segment is orthogonal to the previous segment. "
            "Hold Ctrl to place a free-angle segment."
        )
        controller.set_message_text(
            "Orthogonal AOI tool active. Click points; double-click or press F2 to finish. "
            "Hold Ctrl to bypass orthogonal snapping."
        )
        self._bind_area_of_interest_finish_controls(
            motion_handler=self._on_area_of_interest_orthogonal_motion,
            double_click_handler=self.finish_area_of_interest,
            finish_handler=self.finish_area_of_interest,
        )
        controller.update_area_of_interest_map_coords()
        self._update_area_of_interest_orthogonal_preview()

    @staticmethod
    def _is_orthogonal_override_active(event):
        state = int(getattr(event, "state", 0) or 0)
        return bool(state & 0x0004)

    def _snap_point_perpendicular_to_previous_segment(self, origin_point, candidate_point):
        points = getattr(self.controller, "area_of_interest_points", [])
        if len(points) < 2:
            return candidate_point
        base_start = points[-2]
        base_end = points[-1]
        base_dx = float(base_end[0]) - float(base_start[0])
        base_dy = float(base_end[1]) - float(base_start[1])
        base_length = math.hypot(base_dx, base_dy)
        if base_length <= 1e-9:
            return candidate_point
        perp_unit_x = -base_dy / base_length
        perp_unit_y = base_dx / base_length
        delta_x = float(candidate_point[0]) - float(origin_point[0])
        delta_y = float(candidate_point[1]) - float(origin_point[1])
        projection = (delta_x * perp_unit_x) + (delta_y * perp_unit_y)
        snapped_x = float(origin_point[0]) + (projection * perp_unit_x)
        snapped_y = float(origin_point[1]) + (projection * perp_unit_y)
        return (snapped_x, snapped_y)

    def _resolve_orthogonal_candidate_point(self, event):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget:
            return None
        pixel_x, pixel_y = zoom_widget.canvas_to_image_coords(event.x, event.y)
        candidate_point = (float(pixel_x), float(pixel_y))
        points = getattr(controller, "area_of_interest_points", [])
        if len(points) < 2:
            return candidate_point
        if self._is_orthogonal_override_active(event):
            return candidate_point
        return self._snap_point_perpendicular_to_previous_segment(points[-1], candidate_point)

    def add_area_of_interest_orthogonal_point(self, event):
        controller = self.controller
        if getattr(event, "detail", 1) > 1:
            self.finish_area_of_interest(event)
            return
        candidate_point = self._resolve_orthogonal_candidate_point(event)
        if candidate_point is None:
            return
        controller.area_of_interest_points.append(candidate_point)
        controller.update_area_of_interest_map_coords()
        count = len(controller.area_of_interest_points)
        controller.set_message_text(
            f"Orthogonal AOI point {count} added at ({candidate_point[0]:.1f}, {candidate_point[1]:.1f}). "
            "Double-click or press F2 to finish."
        )
        controller.update_info_label()
        self._update_area_of_interest_orthogonal_preview(event)

    def _on_area_of_interest_orthogonal_motion(self, event):
        self._update_area_of_interest_orthogonal_preview(event)

    def _update_area_of_interest_orthogonal_preview(self, event=None):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget or getattr(controller, "_click_mode", None) != "area_of_interest_orthogonal":
            self._clear_area_of_interest_preview()
            return
        points = getattr(controller, "area_of_interest_points", [])
        if not points:
            self._clear_area_of_interest_preview()
            return
        preview_points = list(points)
        if event is not None:
            candidate_point = self._resolve_orthogonal_candidate_point(event)
            if candidate_point is not None:
                preview_points.append(candidate_point)
        self._draw_area_of_interest_preview_from_points(preview_points)

    def draw_area_of_interest_from_extent(self):
        controller = self.controller
        if not self._validate_area_of_interest_requirements():
            return
        if not self._prompt_export_existing_aoi():
            return
        zoom_widget = controller.zoom_widget
        if not zoom_widget:
            return
        max_x = max(0, int(zoom_widget.imwidth) - 1)
        max_y = max(0, int(zoom_widget.imheight) - 1)
        self._unbind_area_of_interest_finish_controls()
        self._reset_area_of_interest_state()
        controller.area_of_interest_points = [
            (0, 0),
            (max_x, 0),
            (max_x, max_y),
            (0, max_y),
        ]
        controller.update_area_of_interest_map_coords()
        self._update_area_of_interest_shape()
        controller._click_mode = "identify"
        controller.set_canvas_cursor('arrow')
        controller.set_active_tool_button("Identify")
        controller.set_instruction_text("Click the image to report pixel coordinates.")
        controller.set_message_text("Area of interest set from image extent. Identify tool active.")
        controller.update_info_label()

    def add_area_of_interest_point(self, event):
        controller = self.controller
        if getattr(event, "detail", 1) > 1:
            self.finish_area_of_interest(event)
            return
        pixel_x, pixel_y = controller.zoom_widget.canvas_to_image_coords(event.x, event.y)
        controller.area_of_interest_points.append((pixel_x, pixel_y))
        controller.update_area_of_interest_map_coords()
        count = len(controller.area_of_interest_points)
        map_prediction = controller.predict_map_coordinates(pixel_x, pixel_y)
        map_text = (
            f" Map: ({map_prediction[0]:.3f}, {map_prediction[1]:.3f})." if map_prediction else ""
        )
        status_message = (
            f"Area of interest point {count} added at pixel ({pixel_x}, {pixel_y})."
            f"{map_text} \r\nDouble-click or press F2 to finish."
        )
        controller.set_message_text(status_message)
        controller.update_info_label()
        self._update_area_of_interest_preview(event)

    def finish_area_of_interest(self, _event=None):
        controller = self.controller
        current_mode = getattr(controller, "_click_mode", None)
        if current_mode not in {"area_of_interest", "area_of_interest_orthogonal"}:
            return
        if len(controller.area_of_interest_points) < 3:
            messagebox.showerror("Area of Interest", "At least 3 area of interest points are required.")
            return
        controller._click_mode = "identify"
        controller.set_canvas_cursor('arrow')
        controller.update_info_label()
        controller.set_active_tool_button("Identify")
        controller.set_instruction_text("Click the image to report pixel coordinates.")
        self._unbind_area_of_interest_finish_controls()
        self._clear_area_of_interest_preview()
        self._update_area_of_interest_shape()
        controller.set_message_text(
            (
                f"Area of interest set from {len(controller.area_of_interest_points)} point(s). "
                "\r\nIdentify tool active."
            )
        )
        controller.update_area_of_interest_map_coords()

    def _on_area_of_interest_motion(self, event):
        self._update_area_of_interest_preview(event)

    def _draw_area_of_interest_preview_from_points(self, image_points):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget or len(image_points) < 2:
            self._clear_area_of_interest_preview()
            return
        canvas_points = [zoom_widget.image_to_canvas_coords(px, py) for px, py in image_points]
        path_points = list(canvas_points)
        path_points.append(path_points[0])
        coords = []
        for pt in path_points:
            coords.extend(pt)
        canvas = zoom_widget.canvas
        preview_item = getattr(controller, "area_of_interest_preview_item", None)
        try:
            if preview_item and canvas.type(preview_item) == "line":
                canvas.coords(preview_item, *coords)
                canvas.itemconfigure(
                    preview_item,
                    fill=self.AOI_OUTLINE_COLOR,
                    dash=(4, 3),
                    width=2,
                )
            else:
                self._clear_area_of_interest_preview()
                controller.area_of_interest_preview_item = canvas.create_line(
                    *coords,
                    fill=self.AOI_OUTLINE_COLOR,
                    dash=(4, 3),
                    width=2,
                    tags=("aoi-preview",),
                )
            canvas.tag_raise(controller.area_of_interest_preview_item)
        except Exception:
            self._clear_area_of_interest_preview()

    def _update_area_of_interest_preview(self, event=None):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget or getattr(controller, "_click_mode", None) != "area_of_interest":
            self._clear_area_of_interest_preview()
            return
        points = getattr(controller, "area_of_interest_points", [])
        if not points:
            self._clear_area_of_interest_preview()
            return
        preview_image_points = list(points)
        if event is not None:
            pixel_x, pixel_y = zoom_widget.canvas_to_image_coords(event.x, event.y)
            preview_image_points.append((float(pixel_x), float(pixel_y)))
        self._draw_area_of_interest_preview_from_points(preview_image_points)

    def _on_azimuth_motion(self, event):
        controller = self.controller
        if not controller.azimuth_line_points:
            self._clear_azimuth_preview()
            return
        zoom_widget = controller.zoom_widget
        origin = controller.azimuth_line_points[0]
        start_canvas = zoom_widget.image_to_canvas_coords(*origin)
        cursor_point = (
            zoom_widget.canvas.canvasx(event.x),
            zoom_widget.canvas.canvasy(event.y),
        )
        self._update_azimuth_preview(start_canvas, cursor_point)

    def _update_azimuth_preview(self, start_canvas, end_canvas):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget:
            return
        canvas = zoom_widget.canvas
        coords = [start_canvas[0], start_canvas[1], end_canvas[0], end_canvas[1]]
        preview_item = getattr(controller, "azimuth_preview_item", None)
        try:
            if preview_item and canvas.type(preview_item) == 'line':
                canvas.coords(preview_item, *coords)
                canvas.itemconfigure(preview_item, fill="#ffd400", dash=(6, 4), width=3)
            else:
                self._clear_azimuth_preview()
                controller.azimuth_preview_item = canvas.create_line(
                    *coords,
                    fill="#ffd400",
                    dash=(6, 4),
                    width=3,
                    tags=('azimuth-preview',),
                )
            canvas.tag_raise(controller.azimuth_preview_item)
        except Exception:
            self._clear_azimuth_preview()

    def _clear_azimuth_preview(self):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if zoom_widget and getattr(controller, "azimuth_preview_item", None):
            try:
                zoom_widget.canvas.delete(controller.azimuth_preview_item)
            except Exception:
                pass
        controller.azimuth_preview_item = None

    def _on_measure_scale_motion(self, event):
        controller = self.controller
        if not controller.scale_line_points:
            self._clear_scale_preview()
            return
        zoom_widget = controller.zoom_widget
        start_canvas = zoom_widget.image_to_canvas_coords(*controller.scale_line_points[0])
        cursor_point = (
            zoom_widget.canvas.canvasx(event.x),
            zoom_widget.canvas.canvasy(event.y),
        )
        self._update_scale_preview(start_canvas, cursor_point)

    def _update_scale_preview(self, start_canvas, end_canvas):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget:
            return
        canvas = zoom_widget.canvas
        coords = [start_canvas[0], start_canvas[1], end_canvas[0], end_canvas[1]]
        preview_item = getattr(controller, "scale_preview_item", None)
        try:
            if preview_item and canvas.type(preview_item) == 'line':
                canvas.coords(preview_item, *coords)
                canvas.itemconfigure(preview_item, fill="#ff8c00", dash=(6, 4), width=3)
            else:
                self._clear_scale_preview()
                controller.scale_preview_item = canvas.create_line(
                    *coords,
                    fill="#ff8c00",
                    dash=(6, 4),
                    width=3,
                    tags=('scale-preview',),
                )
            canvas.tag_raise(controller.scale_preview_item)
        except Exception:
            self._clear_scale_preview()

    def _clear_synthetic_georef_artifacts(self):
        controller = self.controller
        self._clear_azimuth_preview()
        self._clear_scale_preview()
        controller.azimuth_inputs = None
        controller.azimuth_reference = None
        controller.azimuth_line_points = []
        controller.azimuth_type = None
        controller.scale_line_points = []
        controller.i_sb0 = None
        controller.j_sb0 = None
        controller.i_sb1 = None
        controller.j_sb1 = None
        controller.Dm_scale = None
        controller.scale_value = None
        controller.map_units_per_pixel = None
        controller.synthetic_control_points = None

    def _clear_scale_preview(self):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if zoom_widget and getattr(controller, "scale_preview_item", None):
            try:
                zoom_widget.canvas.delete(controller.scale_preview_item)
            except Exception:
                pass
        controller.scale_preview_item = None

    def _prompt_scale_units(self):
        while True:
            result = simpledialog.askstring("Measure Image Scale", "Enter number of projected map units represented by the line:")
            if result is None:
                return None
            try:
                scale_units = float(result)
                if scale_units <= 0:
                    raise ValueError
                return scale_units
            except ValueError:
                messagebox.showerror("Invalid input", "Map units must be a positive number.")

    def _reset_scale_mode(self, message_text=None):
        controller = self.controller
        controller._click_mode = "identify"
        controller.set_canvas_cursor('arrow')
        controller.set_active_tool_button("Identify")
        controller.set_instruction_text("Click the image to report pixel coordinates.")
        if controller.zoom_widget:
            controller.zoom_widget.set_motion_handler(None)
        if message_text is not None:
            controller.set_message_text(message_text)

    def _complete_scale_measurement(self):
        controller = self.controller
        if len(controller.scale_line_points) < 2:
            return
        zoom_widget = controller.zoom_widget
        if zoom_widget:
            zoom_widget.set_motion_handler(None)

        p1 = controller.scale_line_points[0]
        p2 = controller.scale_line_points[1]
        pixel_distance = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if pixel_distance == 0:
            messagebox.showerror("Invalid measurement", "Scale points must be two distinct locations.")
            self._clear_scale_preview()
            controller.scale_line_points = []
            self._reset_scale_mode("Scale measurement canceled. Identify tool active.")
            return

        scale_units = self._prompt_scale_units()
        if scale_units is None:
            self._clear_scale_preview()
            controller.scale_line_points = []
            self._reset_scale_mode("Scale measurement canceled. Identify tool active.")
            return

        controller.i_sb0 = float(p1[0])
        controller.j_sb0 = float(p1[1])
        controller.i_sb1 = float(p2[0])
        controller.j_sb1 = float(p2[1])
        controller.Dm_scale = float(scale_units)
        controller.scale_value = controller.Dm_scale
        controller.map_units_per_pixel = controller.Dm_scale / pixel_distance

        if zoom_widget:
            start_canvas = zoom_widget.image_to_canvas_coords(*p1)
            end_canvas = zoom_widget.image_to_canvas_coords(*p2)
            self._update_scale_preview(start_canvas, end_canvas)

        controller.update_info_label()
        unit_label = controller.projection_units or "map units"
        message_text = (
            f"Stored scale line from ({p1[0]}, {p1[1]}) to ({p2[0]}, {p2[1]}) "
            f"representing {controller.Dm_scale} {unit_label}.\n"
            f"Map units per pixel: {controller.map_units_per_pixel:.6f} {unit_label}/px."
        )
        controller.update_georef_inputs()
        self._reset_scale_mode(message_text)

    def _clear_area_of_interest_preview(self):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if zoom_widget and getattr(controller, "area_of_interest_preview_item", None):
            try:
                zoom_widget.canvas.delete(controller.area_of_interest_preview_item)
            except Exception:
                pass
        controller.area_of_interest_preview_item = None

    def _bind_area_of_interest_finish_controls(
        self,
        motion_handler=None,
        double_click_handler=None,
        finish_handler=None,
    ):
        controller = self.controller
        self._unbind_area_of_interest_finish_controls()
        finish_callback = finish_handler or self.finish_area_of_interest
        motion_callback = motion_handler or self._on_area_of_interest_motion
        double_click_callback = double_click_handler or finish_callback
        if controller:
            controller.bind("<F2>", finish_callback)
            self._aoi_f2_binding_set = True
        if controller.zoom_widget:
            controller.zoom_widget.set_motion_handler(motion_callback)
            controller.zoom_widget.set_double_click_handler(double_click_callback)

    def _unbind_area_of_interest_finish_controls(self):
        controller = self.controller
        if self._aoi_f2_binding_set:
            try:
                controller.unbind("<F2>")
            except Exception:
                pass
            self._aoi_f2_binding_set = False
        if getattr(controller, "zoom_widget", None):
            try:
                controller.zoom_widget.set_motion_handler(None)
                controller.zoom_widget.set_double_click_handler(None)
            except Exception:
                pass

    def _get_image_extent_pixels(self):
        controller = self.controller
        zoom_widget = getattr(controller, "zoom_widget", None)
        if not zoom_widget:
            return []
        max_x = max(0, int(zoom_widget.imwidth) - 1)
        max_y = max(0, int(zoom_widget.imheight) - 1)
        return [(0, 0), (max_x, 0), (max_x, max_y), (0, max_y)]

    def _has_custom_aoi(self):
        controller = self.controller
        aoi_points = getattr(controller, "area_of_interest_points", []) or []
        if len(aoi_points) < 3:
            return False
        return aoi_points != self._get_image_extent_pixels()

    def _prompt_layer_choice(self, layer_names, default_name, prompt_title, prompt_message):
        if not layer_names:
            return default_name
        layer_list = ", ".join(layer_names)
        prompt_text = f"{prompt_message}\n\nAvailable polygon layers: {layer_list}"
        return simpledialog.askstring(prompt_title, prompt_text, initialvalue=default_name)

    def _remove_shapefile_components(self, shapefile_path):
        base_path = os.path.splitext(shapefile_path)[0]
        extensions = [".shp", ".dbf", ".shx", ".prj", ".cpg", ".qpj", ".sbn", ".sbx", ".shp.xml"]
        for extension in extensions:
            candidate = f"{base_path}{extension}"
            if os.path.exists(candidate):
                try:
                    os.remove(candidate)
                except Exception:
                    return False
        return True

    def _get_arcgis_module(self):
        if importlib.util.find_spec("arcgis") is None:
            return None
        try:
            return importlib.import_module("arcgis")
        except Exception as exc:
            controller = getattr(self, "controller", None)
            if controller is not None:
                controller.arcgis_import_error = exc
            return None

    def _get_arcpy_module(self):
        if importlib.util.find_spec("arcpy") is None:
            return None
        try:
            return importlib.import_module("arcpy")
        except Exception as exc:
            self.controller.arcpy_import_error = exc
            return None

    @staticmethod
    def _format_arcpy_tile_error(import_error):
        if import_error is None:
            return (
                "Publishing a web tile layer requires ArcPy. Run SimpleGeorefGUI from an "
                "ArcGIS Pro Python environment, then try again."
            )
        return (
            "ArcPy is installed but could not be initialized. Open ArcGIS Pro, confirm that "
            "you are signed in with a licensed account, and retry.\n\n"
            f"Import error details:\n{import_error}"
        )

    def _get_arcgis_publish_destinations(self, gis, status_callback=None):
        """Return folders, groups, and owned hosted tile layers for publishing."""
        user = gis.users.me
        folders = []
        folders_manager = getattr(gis.content, "folders", None)
        if folders_manager is not None:
            folder_objects = list(folders_manager.list(owner=user) or [])
            for folder in folder_objects:
                properties = getattr(folder, "properties", {}) or {}
                folder_id = str(properties.get("id") or "")
                label = str(
                    getattr(folder, "name", "")
                    or properties.get("title")
                    or properties.get("name")
                    or "Root Folder"
                )
                if folder_id.lower() == "root folder" or label.lower() == "root folder":
                    folder_id = ""
                    label = "My Content (root)"
                folders.append({"id": folder_id, "label": label})
        else:
            folders.append({"id": "", "label": "My Content (root)"})
            for folder in list(getattr(user, "folders", []) or []):
                folder_id = str(folder.get("id") or "")
                label = str(folder.get("title") or folder_id)
                folders.append({"id": folder_id, "label": label})

        if not folders:
            folders = [{"id": "", "label": "My Content (root)"}]
        folders.sort(key=lambda entry: (entry["id"] != "", entry["label"].casefold()))

        groups = []
        for group in list(getattr(user, "groups", []) or []):
            if isinstance(group, dict):
                group_id = str(group.get("id") or "")
                group_title = str(group.get("title") or group_id)
            else:
                group_id = str(getattr(group, "id", "") or "")
                group_title = str(getattr(group, "title", "") or group_id)
            if group_id:
                groups.append({"id": group_id, "label": group_title})
        groups.sort(key=lambda entry: entry["label"].casefold())

        username = str(getattr(user, "username", "") or "").strip()
        try:
            candidate_tile_items = []
            search_start = 1
            while search_start > 0:
                search_page = gis.content.advanced_search(
                    query=f'owner:"{username}" AND type:"Map Service"',
                    max_items=100,
                    start=search_start,
                    sort_field="title",
                    sort_order="asc",
                )
                candidate_tile_items.extend(list(search_page.get("results") or []))
                next_start = int(search_page.get("nextStart", -1) or -1)
                if next_start <= search_start:
                    break
                search_start = next_start
        except Exception:
            candidate_tile_items = list(
                gis.content.search(
                    query=f'owner:"{username}" AND type:"Map Service"',
                    item_type="Map Service",
                    max_items=100,
                    outside_org=False,
                )
                or []
            )

        tile_layers = []
        seen_tile_ids = set()
        for item in candidate_tile_items:
            if not is_owned_hosted_tile_layer(item, username):
                continue
            item_id = str(getattr(item, "id", "") or "").strip()
            if not item_id or item_id in seen_tile_ids:
                continue
            seen_tile_ids.add(item_id)
            item_title = str(getattr(item, "title", "") or item_id).strip()
            item_url = str(getattr(item, "url", "") or "").strip()
            url_parts = urlparse(item_url).path.rstrip("/").split("/")
            service_name = url_parts[-2] if len(url_parts) >= 2 else item_title
            tile_layers.append(
                {
                    "id": item_id,
                    "title": item_title,
                    "url": item_url,
                    "service_name": service_name,
                    "label": f"{item_title} — {service_name} ({item_id[:8]})",
                }
            )
        tile_layers.sort(key=lambda entry: entry["label"].casefold())
        self._set_arcgis_status(
            status_callback,
            (
                f"Loaded {len(folders)} content folders, {len(groups)} groups, "
                f"and {len(tile_layers)} owned tile layers."
            ),
        )
        return folders, groups, tile_layers

    @staticmethod
    def _format_arcgis_import_error(import_error):
        if import_error is None:
            return "ArcGIS API for Python is not available. Install the 'arcgis' package to use this feature."

        error_text = str(import_error).strip() or repr(import_error)
        if "Product License has not been initialized" in error_text:
            return (
                "ArcGIS API import failed because ArcPy could not initialize an ArcGIS Pro license.\n\n"
                "To use ArcGIS Online export in this session:\n"
                "1. Open ArcGIS Pro and sign in with a licensed account.\n"
                "2. Keep ArcGIS Pro open, then retry the export.\n\n"
                f"Import error details:\n{error_text}"
            )

        return (
            "ArcGIS API for Python is installed, but it could not be imported in this environment.\n\n"
            f"Import error details:\n{error_text}"
        )

    def _set_arcgis_status(self, status_callback, message):
        print(f"ArcGIS Online: {message}")
        if status_callback is not None:
            status_callback(message)

    @staticmethod
    def _drain_progress_messages(status_queue, controller, title_text):
        while True:
            try:
                next_message = status_queue.get_nowait()
            except queue.Empty:
                break
            controller.show_progress(title_text, next_message)

    def _run_with_progress_dialog(self, title_text, initial_message, worker_callback):
        controller = self.controller
        status_queue = queue.Queue()
        result_holder = {"value": None, "error": None}

        def status_callback(message_text):
            status_queue.put(message_text)

        def worker():
            try:
                result_holder["value"] = worker_callback(status_callback)
            except Exception as exc:
                result_holder["error"] = exc

        controller.show_progress(title_text, initial_message)
        worker_thread = threading.Thread(target=worker, daemon=True)
        worker_thread.start()

        while worker_thread.is_alive():
            self._drain_progress_messages(status_queue, controller, title_text)
            try:
                controller.update()
            except tk.TclError:
                break
            time.sleep(0.02)

        worker_thread.join(timeout=0.2)
        self._drain_progress_messages(status_queue, controller, title_text)
        controller.hide_progress()

        if result_holder["error"] is not None:
            raise result_holder["error"]
        return result_holder["value"]

    def sign_out_arcgis(self, silent=False):
        controller = self.controller
        had_session = bool(getattr(controller, "arcgis_session", None))
        controller.arcgis_session = None
        controller.arcgis_layer_cache = None
        controller.update_arcgis_status_label()
        self._clear_arcgis_oauth_cache()
        if not silent:
            if had_session:
                messagebox.showinfo("ArcGIS Online", "Signed out and cleared local ArcGIS token cache.")
            else:
                messagebox.showinfo("ArcGIS Online", "No active ArcGIS session was found. Local ArcGIS token cache was cleared.")

    def _prompt_for_arcgis_sso_code(self, prompt_text, authorize_url=""):
        return ArcGISOAuthCodeDialog.prompt(
            self.controller,
            prompt_text=prompt_text,
            authorize_url=authorize_url,
        )

    def _read_arcgis_signin_settings(self):
        defaults = {
            "portal_url": "https://tdec.maps.arcgis.com",
            "oauth_client_id": "",
            "oauth_client_secret": "",
            "oauth_redirect_uri": DEFAULT_ARCGIS_OAUTH_REDIRECT_URI,
            "oauth_expiration_minutes": 20160,
        }
        settings_path = user_data_path(PORTAL_SETTINGS_FILENAME)
        packaged_settings_path = package_resource_path(PORTAL_SETTINGS_FILENAME)
        legacy_settings_path = package_resource_path(LEGACY_PORTAL_SETTINGS_FILENAME)
        try:
            settings_path.parent.mkdir(parents=True, exist_ok=True)
            settings_to_read = next(
                (
                    path
                    for path in (
                        settings_path,
                        legacy_settings_path,
                        packaged_settings_path,
                    )
                    if path.exists()
                ),
                None,
            )
            if settings_to_read is not None:
                with open(settings_to_read, "r", encoding="utf-8") as settings_file:
                    loaded_settings = json.load(settings_file)
                if isinstance(loaded_settings, dict):
                    defaults.update({k: v for k, v in loaded_settings.items() if v is not None})
                if settings_to_read != settings_path:
                    with open(settings_path, "w", encoding="utf-8") as settings_file:
                        json.dump(defaults, settings_file, indent=2)
            else:
                with open(settings_path, "w", encoding="utf-8") as settings_file:
                    json.dump(defaults, settings_file, indent=2)
        except Exception:
            pass
        return defaults

    def _read_arcgis_oauth_client_id(self, existing_session=None):
        if isinstance(existing_session, dict):
            existing_client_id = str(existing_session.get("oauth_client_id", "") or "").strip()
            if existing_client_id:
                return existing_client_id
        settings = self._read_arcgis_signin_settings()
        return str(settings.get("oauth_client_id", "") or "").strip()

    def _read_arcgis_oauth_client_secret(self):
        settings = self._read_arcgis_signin_settings()
        return str(settings.get("oauth_client_secret", "") or "").strip()

    def _read_arcgis_oauth_redirect_uri(self):
        settings = self._read_arcgis_signin_settings()
        redirect_uri = str(settings.get("oauth_redirect_uri", "") or "").strip()
        if redirect_uri:
            return redirect_uri
        return DEFAULT_ARCGIS_OAUTH_REDIRECT_URI

    def _read_arcgis_oauth_expiration_minutes(self):
        settings = self._read_arcgis_signin_settings()
        raw_value = settings.get("oauth_expiration_minutes", 20160)
        try:
            expiration_value = int(raw_value)
        except Exception:
            expiration_value = 20160
        return max(1, min(20160, expiration_value))

    def _arcgis_oauth_cache_path(self):
        return str(user_data_path(ARCGIS_OAUTH_SESSION_FILENAME))

    def _legacy_arcgis_oauth_cache_path(self):
        return str(package_resource_path(LEGACY_ARCGIS_OAUTH_SESSION_FILENAME))

    def _source_arcgis_oauth_cache_path(self):
        return str(package_resource_path(ARCGIS_OAUTH_SESSION_FILENAME))

    def _load_arcgis_oauth_cache(self):
        cache_path = self._arcgis_oauth_cache_path()
        legacy_cache_paths = (
            self._source_arcgis_oauth_cache_path(),
            self._legacy_arcgis_oauth_cache_path(),
        )
        try:
            cache_to_read = cache_path
            if not os.path.exists(cache_to_read):
                cache_to_read = next(
                    (path for path in legacy_cache_paths if os.path.exists(path)),
                    cache_path,
                )
            if not os.path.exists(cache_to_read):
                return {"sso": {}, "direct": {}}
            with open(cache_to_read, "r", encoding="utf-8") as cache_file:
                payload = json.load(cache_file)
            if isinstance(payload, dict):
                if "sso" in payload or "direct" in payload:
                    sso_cache = payload.get("sso", {})
                    direct_cache = payload.get("direct", {})
                    if not isinstance(sso_cache, dict):
                        sso_cache = {}
                    if not isinstance(direct_cache, dict):
                        direct_cache = {}
                    normalized_payload = {"sso": sso_cache, "direct": direct_cache}
                    if cache_to_read != cache_path:
                        if self._save_arcgis_oauth_cache(normalized_payload):
                            self._remove_legacy_arcgis_oauth_cache(cache_to_read)
                    return normalized_payload
                # Backward compatibility: legacy cache was a flat SSO payload.
                normalized_payload = {"sso": payload, "direct": {}}
                if cache_to_read != cache_path:
                    if self._save_arcgis_oauth_cache(normalized_payload):
                        self._remove_legacy_arcgis_oauth_cache(cache_to_read)
                return normalized_payload
        except Exception:
            pass
        return {"sso": {}, "direct": {}}

    def _save_arcgis_oauth_cache(self, cache_payload):
        if not isinstance(cache_payload, dict):
            cache_payload = {}
        sso_cache = cache_payload.get("sso", {})
        direct_cache = cache_payload.get("direct", {})
        if not isinstance(sso_cache, dict):
            sso_cache = {}
        if not isinstance(direct_cache, dict):
            direct_cache = {}
        final_payload = {"sso": sso_cache, "direct": direct_cache}
        cache_path = self._arcgis_oauth_cache_path()
        try:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as cache_file:
                json.dump(final_payload, cache_file, indent=2)
            try:
                os.chmod(cache_path, 0o600)
            except OSError:
                pass
            return True
        except Exception:
            return False

    def _remove_legacy_arcgis_oauth_cache(self, cache_path):
        try:
            os.remove(cache_path)
        except OSError:
            pass

    def _clear_arcgis_oauth_cache(self):
        for cache_path in (
            self._arcgis_oauth_cache_path(),
            self._source_arcgis_oauth_cache_path(),
            self._legacy_arcgis_oauth_cache_path(),
        ):
            try:
                if os.path.exists(cache_path):
                    os.remove(cache_path)
            except Exception:
                pass

    def _is_arcgis_sso_cache_compatible(self, sso_cache, portal_url, oauth_client_id):
        if not isinstance(sso_cache, dict):
            return False
        if str(sso_cache.get("portal_url", "") or "").strip() != portal_url:
            return False
        if str(sso_cache.get("oauth_client_id", "") or "").strip() != oauth_client_id:
            return False
        return True

    def _build_arcgis_token_endpoint(self, portal_url):
        return f"{str(portal_url or '').rstrip('/')}/sharing/rest/oauth2/token"

    def _build_arcgis_authorize_endpoint(self, portal_url):
        return f"{str(portal_url or '').rstrip('/')}/sharing/rest/oauth2/authorize"

    def _request_arcgis_oauth_token(self, portal_url, token_params):
        token_endpoint = self._build_arcgis_token_endpoint(portal_url)
        post_params = dict(token_params)
        post_params["f"] = "json"
        post_body = urlencode(post_params).encode("utf-8")
        request = Request(
            token_endpoint,
            data=post_body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if not isinstance(payload, dict):
            raise RuntimeError("ArcGIS OAuth response was not valid JSON.")
        error_payload = payload.get("error")
        if isinstance(error_payload, dict):
            message = error_payload.get("message") or error_payload.get("error_description") or str(error_payload)
            raise RuntimeError(str(message))
        if payload.get("access_token"):
            return payload
        raise RuntimeError("ArcGIS OAuth response did not include an access token.")

    def _build_gis_from_token(self, portal_url, access_token):
        from arcgis.gis import GIS

        gis = GIS(portal_url, token=access_token, verify_cert=True)
        _ = gis.users.me
        return gis

    def _get_arcgis_token_expiration_epoch(self, gis):
        connection = getattr(gis, "_con", None)
        if connection is None:
            return 0.0

        candidate_values = [
            getattr(connection, "_token_expires", None),
            getattr(connection, "token_expires", None),
            getattr(connection, "_expires", None),
            getattr(connection, "expires", None),
        ]
        for candidate in candidate_values:
            if candidate is None:
                continue
            parsed_value = None
            try:
                if hasattr(candidate, "timestamp"):
                    parsed_value = float(candidate.timestamp())
                elif isinstance(candidate, (int, float)):
                    parsed_value = float(candidate)
                else:
                    candidate_text = str(candidate).strip()
                    if candidate_text:
                        parsed_value = float(candidate_text)
            except Exception:
                parsed_value = None
            if parsed_value is None:
                continue
            # Handle millisecond epoch values.
            if parsed_value > 100000000000:
                parsed_value = parsed_value / 1000.0
            if parsed_value > 1000000000:
                return parsed_value
        return 0.0

    def _cache_arcgis_direct_session(self, gis, portal_url, username, oauth_client_id):
        connection = getattr(gis, "_con", None)
        access_token = ""
        if connection is not None:
            try:
                access_token = str(getattr(connection, "token", "") or "").strip()
            except Exception:
                access_token = ""
        if not access_token:
            return

        expires_at = self._get_arcgis_token_expiration_epoch(gis)
        if expires_at <= time.time():
            expires_at = time.time() + (50 * 60)

        cache_root = self._load_arcgis_oauth_cache()
        cache_root["direct"] = {
            "portal_url": str(portal_url or "").strip(),
            "oauth_client_id": str(oauth_client_id or "").strip(),
            "username": str(username or "").strip(),
            "access_token": access_token,
            "access_token_expires_at": float(expires_at),
            "saved_at": time.time(),
        }
        self._save_arcgis_oauth_cache(cache_root)

    def _restore_arcgis_direct_session(self, portal_url, oauth_client_id, query_text="", status_callback=None):
        cache_root = self._load_arcgis_oauth_cache()
        direct_cache = cache_root.get("direct", {})
        if not isinstance(direct_cache, dict):
            return None

        cached_portal_url = str(direct_cache.get("portal_url", "") or "").strip()
        if cached_portal_url != str(portal_url or "").strip():
            return None

        access_token = str(direct_cache.get("access_token", "") or "").strip()
        access_token_expires_at = float(direct_cache.get("access_token_expires_at", 0) or 0)
        if not access_token:
            return None
        if access_token_expires_at and time.time() >= access_token_expires_at:
            return None

        try:
            self._set_arcgis_status(status_callback, "Restoring ArcGIS Online session from cached token...")
            gis = self._build_gis_from_token(portal_url, access_token)
            resolved_username = getattr(gis.users.me, "username", "") or str(direct_cache.get("username", "") or "")
            self._set_arcgis_status(status_callback, f"Restored sign-in as {resolved_username}.")
            return self._create_arcgis_session(
                gis,
                portal_url,
                resolved_username,
                query_text,
                oauth_client_id,
                auth_mode="direct",
            )
        except Exception:
            return None

    def _create_arcgis_session(self, gis, portal_url, username, query_text, oauth_client_id, auth_mode=""):
        return {
            "gis": gis,
            "portal_url": portal_url,
            "username": username,
            "query_text": query_text,
            "oauth_client_id": oauth_client_id,
            "auth_mode": str(auth_mode or "").strip(),
        }

    def _restore_arcgis_sso_session(self, portal_url, oauth_client_id, query_text="", status_callback=None):
        oauth_client_id = str(oauth_client_id or "").strip()
        portal_url = str(portal_url or "").strip()
        if not oauth_client_id or not portal_url:
            return None

        cache_root = self._load_arcgis_oauth_cache()
        sso_cache = cache_root.get("sso", {})
        if not self._is_arcgis_sso_cache_compatible(sso_cache, portal_url, oauth_client_id):
            return None

        refresh_token = str(sso_cache.get("refresh_token", "") or "").strip()
        if not refresh_token:
            return None

        oauth_redirect_uri = str(
            sso_cache.get("oauth_redirect_uri", "") or self._read_arcgis_oauth_redirect_uri()
        ).strip()
        refresh_expires_at = float(sso_cache.get("refresh_token_expires_at", 0) or 0)
        now_time = time.time()
        if refresh_expires_at and now_time >= refresh_expires_at:
            self._clear_arcgis_oauth_cache()
            return None

        try:
            self._set_arcgis_status(status_callback, "Restoring ArcGIS Online session from local sign-in cache...")
            token_payload = None
            if oauth_redirect_uri:
                try:
                    token_payload = self._request_arcgis_oauth_token(
                        portal_url,
                        {
                            "client_id": oauth_client_id,
                            "grant_type": "exchange_refresh_token",
                            "refresh_token": refresh_token,
                            "redirect_uri": oauth_redirect_uri,
                        },
                    )
                except Exception:
                    token_payload = None
            if token_payload is None:
                token_payload = self._request_arcgis_oauth_token(
                    portal_url,
                    {
                        "client_id": oauth_client_id,
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                    },
                )
            access_token = str(token_payload.get("access_token", "") or "").strip()
            if not access_token:
                return None
            access_expires_in = int(token_payload.get("expires_in") or 0)
            access_expires_at = now_time + max(0, access_expires_in)
            refreshed_refresh_token = str(token_payload.get("refresh_token", "") or refresh_token).strip()
            refresh_expires_in = int(token_payload.get("refresh_token_expires_in") or 0)
            if refresh_expires_in > 0:
                refresh_expires_at = now_time + refresh_expires_in
            gis = self._build_gis_from_token(portal_url, access_token)
            resolved_username = getattr(gis.users.me, "username", "") or str(sso_cache.get("username", "") or "")

            sso_cache["portal_url"] = portal_url
            sso_cache["oauth_client_id"] = oauth_client_id
            sso_cache["oauth_redirect_uri"] = oauth_redirect_uri
            sso_cache["username"] = resolved_username
            sso_cache["refresh_token"] = refreshed_refresh_token
            sso_cache["refresh_token_expires_at"] = refresh_expires_at
            sso_cache["access_token"] = access_token
            sso_cache["access_token_expires_at"] = access_expires_at
            cache_root["sso"] = sso_cache
            self._save_arcgis_oauth_cache(cache_root)
            self._set_arcgis_status(status_callback, f"Restored sign-in as {resolved_username}.")
            return self._create_arcgis_session(
                gis,
                portal_url,
                resolved_username,
                query_text,
                oauth_client_id,
                auth_mode="sso",
            )
        except Exception:
            return None

    def _extract_arcgis_oauth_code(self, pasted_text):
        code_text = str(pasted_text or "").strip()
        if not code_text:
            return ""
        if "://" not in code_text and "code=" not in code_text:
            return code_text
        try:
            parsed = urlparse(code_text)
            query_values = parse_qs(parsed.query)
            query_code = query_values.get("code")
            if query_code:
                return str(query_code[0]).strip()
            fragment_values = parse_qs(parsed.fragment)
            fragment_code = fragment_values.get("code")
            if fragment_code:
                return str(fragment_code[0]).strip()
        except Exception:
            return code_text
        return code_text

    def _build_arcgis_pkce_pair(self):
        code_verifier = secrets.token_urlsafe(64).rstrip("=")
        if len(code_verifier) < 43:
            code_verifier = f"{code_verifier}{'A' * (43 - len(code_verifier))}"
        if len(code_verifier) > 128:
            code_verifier = code_verifier[:128]
        challenge_digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
        code_challenge = base64.urlsafe_b64encode(challenge_digest).decode("ascii").rstrip("=")
        return code_verifier, code_challenge

    def _is_loopback_redirect_uri(self, redirect_uri):
        parsed_uri = urlparse(str(redirect_uri or "").strip())
        if parsed_uri.scheme.lower() != "http":
            return False
        return (parsed_uri.hostname or "").strip().lower() in {"127.0.0.1", "localhost"}

    def _start_arcgis_oauth_callback_server(self, redirect_uri):
        parsed_uri = urlparse(str(redirect_uri or "").strip())
        callback_host = (parsed_uri.hostname or "").strip()
        callback_port = parsed_uri.port
        callback_path = parsed_uri.path or "/"
        if not callback_host or callback_port is None:
            raise RuntimeError("OAuth callback redirect URI must include an explicit host and port.")

        callback_queue = queue.Queue(maxsize=1)

        def _queue_payload(payload):
            try:
                callback_queue.put_nowait(payload)
            except Exception:
                pass

        class ArcGISOAuthCallbackHandler(BaseHTTPRequestHandler):
            def log_message(self, _format, *_args):
                return

            def do_GET(self):
                parsed_request = urlparse(self.path or "/")
                if parsed_request.path != callback_path:
                    self.send_response(404)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(b"Not Found")
                    return

                query_payload = parse_qs(parsed_request.query)
                code_value = str((query_payload.get("code") or [""])[0]).strip()
                state_value = str((query_payload.get("state") or [""])[0]).strip()
                error_value = str((query_payload.get("error") or [""])[0]).strip()
                error_description = str((query_payload.get("error_description") or [""])[0]).strip()
                if code_value:
                    _queue_payload({"code": code_value, "state": state_value})
                    html_body = (
                        "<html><body><h2>ArcGIS sign-in complete.</h2>"
                        "<p>You can close this window and return to SimpleGeorefGUI.</p></body></html>"
                    )
                else:
                    _queue_payload(
                        {
                            "state": state_value,
                            "error": error_value or "authorization_failed",
                            "error_description": error_description,
                        }
                    )
                    html_body = (
                        "<html><body><h2>ArcGIS sign-in did not complete.</h2>"
                        "<p>Return to SimpleGeorefGUI for details.</p></body></html>"
                    )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(html_body.encode("utf-8"))

        callback_server = ThreadingHTTPServer((callback_host, callback_port), ArcGISOAuthCallbackHandler)
        callback_thread = threading.Thread(target=callback_server.serve_forever, daemon=True)
        callback_thread.start()
        return callback_server, callback_thread, callback_queue

    def _stop_arcgis_oauth_callback_server(self, callback_server, callback_thread):
        if callback_server is not None:
            try:
                callback_server.shutdown()
            except Exception:
                pass
            try:
                callback_server.server_close()
            except Exception:
                pass
        if callback_thread is not None:
            try:
                callback_thread.join(timeout=1.0)
            except Exception:
                pass

    def _wait_for_arcgis_callback_payload(self, callback_queue, timeout_seconds=300):
        timeout_seconds = max(1, int(timeout_seconds))
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            remaining_seconds = max(0.0, deadline - time.time())
            poll_timeout = min(0.2, remaining_seconds)
            try:
                return callback_queue.get(timeout=poll_timeout)
            except queue.Empty:
                try:
                    self.controller.update()
                except Exception:
                    pass
        return None

    def _authenticate_arcgis_login(
        self,
        portal_url,
        username,
        password,
        query_text="",
        status_callback=None,
        oauth_client_id="",
    ):
        self._set_arcgis_status(status_callback, f"Signing in to {portal_url} as {username}...")
        try:
            from arcgis.gis import GIS

            gis = GIS(portal_url, username, password, verify_cert=True)
            _ = gis.users.me
        except Exception as exc:
            self._set_arcgis_status(status_callback, f"Sign-in failed: {exc}")
            messagebox.showerror("ArcGIS Online", f"Unable to sign in: {exc}")
            return None

        resolved_username = getattr(gis.users.me, "username", username)
        self._set_arcgis_status(status_callback, f"Signed in as {resolved_username}.")
        self._cache_arcgis_direct_session(
            gis,
            portal_url=portal_url,
            username=resolved_username,
            oauth_client_id=str(oauth_client_id or "").strip(),
        )
        return self._create_arcgis_session(
            gis,
            portal_url,
            resolved_username,
            query_text,
            str(oauth_client_id or "").strip(),
            auth_mode="direct",
        )

    def _authenticate_arcgis_sso_login(self, portal_url, query_text="", status_callback=None, oauth_client_id=""):
        portal_url = str(portal_url or "").strip()
        oauth_client_id = str(oauth_client_id or "").strip()
        oauth_client_secret = self._read_arcgis_oauth_client_secret()
        oauth_redirect_uri = self._read_arcgis_oauth_redirect_uri()
        oauth_expiration_minutes = self._read_arcgis_oauth_expiration_minutes()

        if not portal_url:
            messagebox.showerror("ArcGIS Online", "Portal URL is required for browser sign-in.")
            return None
        if not oauth_client_id:
            messagebox.showerror(
                "ArcGIS Online",
                "Browser sign-in requires an OAuth client ID.\n\n"
                "Set 'oauth_client_id' in georef_portal_settings.json and try again.",
            )
            self._set_arcgis_status(status_callback, "Browser sign-in unavailable: OAuth client ID not configured.")
            return None

        restored_session = self._restore_arcgis_sso_session(
            portal_url,
            oauth_client_id,
            query_text=query_text,
            status_callback=status_callback,
        )
        if restored_session:
            return restored_session

        try:
            authorize_state = f"simple-georef-{int(time.time())}"
            code_verifier, code_challenge = self._build_arcgis_pkce_pair()
            authorize_params = {
                "client_id": oauth_client_id,
                "response_type": "code",
                "redirect_uri": oauth_redirect_uri,
                "state": authorize_state,
                "expiration": oauth_expiration_minutes,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
            authorize_url = f"{self._build_arcgis_authorize_endpoint(portal_url)}?{urlencode(authorize_params)}"

            authorization_code = ""
            callback_state = ""
            if self._is_loopback_redirect_uri(oauth_redirect_uri):
                callback_server = None
                callback_thread = None
                try:
                    callback_server, callback_thread, callback_queue = self._start_arcgis_oauth_callback_server(
                        oauth_redirect_uri
                    )
                    self._set_arcgis_status(status_callback, "Opening browser for ArcGIS Online sign-in...")
                    webbrowser.open(authorize_url, new=2)
                    callback_payload = self._wait_for_arcgis_callback_payload(callback_queue, timeout_seconds=300)
                finally:
                    self._stop_arcgis_oauth_callback_server(callback_server, callback_thread)

                if callback_payload is None:
                    messagebox.showerror(
                        "ArcGIS Online",
                        "No OAuth callback response was captured before timeout.\n"
                        "Verify that your OAuth redirect URI in ArcGIS exactly matches:\n"
                        f"{oauth_redirect_uri}",
                    )
                    self._set_arcgis_status(status_callback, "Browser sign-in failed: callback timeout.")
                    return None
                callback_state = str(callback_payload.get("state", "") or "").strip()
                if callback_payload.get("error"):
                    error_text = str(callback_payload.get("error_description") or callback_payload.get("error") or "")
                    raise RuntimeError(error_text or "Authorization was denied by ArcGIS.")
                authorization_code = str(callback_payload.get("code", "") or "").strip()
            else:
                self._set_arcgis_status(status_callback, "Opening browser for ArcGIS Online sign-in...")
                webbrowser.open(authorize_url, new=2)
                code_prompt = (
                    "Browser sign-in opened.\n\n"
                    "1) Complete sign-in in your browser.\n"
                    "2) Copy the authorization code (or paste the full callback URL).\n"
                    "3) Paste it below.\n\n"
                    f"If using redirect URI {DEFAULT_ARCGIS_OAUTH_REDIRECT_URI}, "
                    "copy the value after 'SUCCESS code='.\n\n"
                    "If your browser did not launch automatically, use 'Copy Sign-In URL' and open it manually."
                )
                entered_text = self._prompt_for_arcgis_sso_code(code_prompt, authorize_url=authorize_url)
                if entered_text is None:
                    self._set_arcgis_status(status_callback, "Browser sign-in canceled.")
                    return None

                authorization_code = self._extract_arcgis_oauth_code(entered_text)
                if not authorization_code:
                    messagebox.showerror("ArcGIS Online", "No authorization code was entered.")
                    self._set_arcgis_status(status_callback, "Browser sign-in canceled: no authorization code entered.")
                    return None
                parsed_entry = urlparse(str(entered_text or "").strip())
                state_from_entry = parse_qs(parsed_entry.query).get("state")
                if state_from_entry:
                    callback_state = str(state_from_entry[0] or "").strip()

            if callback_state and callback_state != authorize_state:
                messagebox.showerror(
                    "ArcGIS Online",
                    "Authorization response state did not match the request state.\n"
                    "Restart browser sign-in and try again.",
                )
                self._set_arcgis_status(status_callback, "Browser sign-in failed: state mismatch.")
                return None
            if not authorization_code:
                messagebox.showerror("ArcGIS Online", "No authorization code was received from ArcGIS.")
                self._set_arcgis_status(status_callback, "Browser sign-in failed: no authorization code returned.")
                return None

            token_params = {
                "client_id": oauth_client_id,
                "grant_type": "authorization_code",
                "code": authorization_code,
                "redirect_uri": oauth_redirect_uri,
                "code_verifier": code_verifier,
            }
            if oauth_client_secret:
                token_params["client_secret"] = oauth_client_secret
            self._set_arcgis_status(status_callback, "Exchanging authorization code for ArcGIS token...")
            token_payload = self._request_arcgis_oauth_token(portal_url, token_params)

            access_token = str(token_payload.get("access_token", "") or "").strip()
            refresh_token = str(token_payload.get("refresh_token", "") or "").strip()
            if not access_token:
                raise RuntimeError("ArcGIS token response did not return an access token.")
            if not refresh_token:
                raise RuntimeError("ArcGIS token response did not return a refresh token.")

            now_time = time.time()
            access_expires_in = int(token_payload.get("expires_in") or 0)
            refresh_expires_in = int(token_payload.get("refresh_token_expires_in") or 0)
            access_expires_at = now_time + max(0, access_expires_in)
            if refresh_expires_in > 0:
                refresh_expires_at = now_time + refresh_expires_in
            else:
                refresh_expires_at = now_time + 14 * 24 * 60 * 60

            gis = self._build_gis_from_token(portal_url, access_token)
            resolved_username = getattr(gis.users.me, "username", "")
            cache_root = self._load_arcgis_oauth_cache()
            cache_root["sso"] = {
                "portal_url": portal_url,
                "oauth_client_id": oauth_client_id,
                "oauth_redirect_uri": oauth_redirect_uri,
                "username": resolved_username,
                "refresh_token": refresh_token,
                "refresh_token_expires_at": refresh_expires_at,
                "access_token": access_token,
                "access_token_expires_at": access_expires_at,
                "saved_at": now_time,
            }
            self._save_arcgis_oauth_cache(cache_root)
            self._set_arcgis_status(status_callback, f"Signed in as {resolved_username}.")
            return self._create_arcgis_session(
                gis,
                portal_url,
                resolved_username,
                query_text,
                oauth_client_id,
                auth_mode="sso",
            )
        except Exception as exc:
            self._set_arcgis_status(status_callback, f"Browser sign-in failed: {exc}")
            messagebox.showerror("ArcGIS Online", f"Unable to complete browser sign-in: {exc}")
            return None

    def _prompt_for_arcgis_layer_query(self, existing_session):
        updated_query_text = simpledialog.askstring(
            "ArcGIS Online",
            "Filter layer search (optional):",
            parent=self.controller,
            initialvalue=existing_session.get("query_text", ""),
        )
        if updated_query_text is None:
            return None
        existing_session["query_text"] = updated_query_text.strip()
        self.controller.arcgis_session = existing_session
        return existing_session

    def _refresh_arcgis_access_token_if_possible(self, existing_session=None, portal_url=None, query_text="", status_callback=None):
        session = existing_session if isinstance(existing_session, dict) else getattr(self.controller, "arcgis_session", None)
        if not isinstance(session, dict):
            return None

        resolved_portal_url = str(portal_url or session.get("portal_url", "") or "").strip()
        oauth_client_id = self._read_arcgis_oauth_client_id(existing_session=session)
        if not resolved_portal_url or not oauth_client_id:
            return session

        sso_cache = self._load_arcgis_oauth_cache().get("sso", {})
        if not self._is_arcgis_sso_cache_compatible(sso_cache, resolved_portal_url, oauth_client_id):
            return session

        refresh_expires_at = float(sso_cache.get("refresh_token_expires_at", 0) or 0)
        if refresh_expires_at and time.time() >= refresh_expires_at:
            return session

        refreshed_session = self._restore_arcgis_sso_session(
            resolved_portal_url,
            oauth_client_id,
            query_text=query_text or session.get("query_text", ""),
            status_callback=status_callback,
        )
        if refreshed_session is not None:
            self.controller.arcgis_session = refreshed_session
            self.controller.update_arcgis_status_label()
            return refreshed_session
        return session

    def _connect_arcgis(self, force_prompt=False, load_feature_layers=True):
        controller = self.controller
        controller.arcgis_import_error = None
        arcgis_module = self._get_arcgis_module()
        if arcgis_module is None:
            import_error = getattr(controller, "arcgis_import_error", None)
            messagebox.showerror("ArcGIS Online", self._format_arcgis_import_error(import_error))
            return None

        existing_session = getattr(controller, "arcgis_session", None)
        existing_session = self._refresh_arcgis_access_token_if_possible(existing_session=existing_session)
        if not force_prompt and existing_session and existing_session.get("gis") is not None:
            try:
                _ = existing_session["gis"].users.me
                if load_feature_layers:
                    return self._prompt_for_arcgis_layer_query(existing_session)
                return existing_session
            except Exception:
                controller.arcgis_session = None
                controller.update_arcgis_status_label()

        signin_settings = self._read_arcgis_signin_settings()
        portal_url = ""
        username = ""
        query_text = ""
        if existing_session:
            portal_url = existing_session.get("portal_url", "")
            username = existing_session.get("username", "")
            query_text = existing_session.get("query_text", "")
        if not username:
            username = str(signin_settings.get("username", "") or "").strip()
        portal_url = str(portal_url or signin_settings.get("portal_url") or "https://tdec.maps.arcgis.com").strip()
        oauth_client_id = self._read_arcgis_oauth_client_id(existing_session=existing_session or {})

        if not force_prompt and oauth_client_id:
            restored_session = self._restore_arcgis_sso_session(
                portal_url,
                oauth_client_id,
                query_text=query_text,
            )
            if restored_session is not None:
                controller.arcgis_session = restored_session
                controller.update_arcgis_status_label()
                if load_feature_layers:
                    return self._prompt_for_arcgis_layer_query(restored_session)
                return restored_session

        if not force_prompt:
            restored_direct_session = self._restore_arcgis_direct_session(
                portal_url,
                oauth_client_id,
                query_text=query_text,
            )
            if restored_direct_session is not None:
                controller.arcgis_session = restored_direct_session
                controller.update_arcgis_status_label()
                if load_feature_layers:
                    return self._prompt_for_arcgis_layer_query(restored_direct_session)
                return restored_direct_session

        login_result = ArcGISLoginDialog.prompt(
            controller,
            portal_url=portal_url,
            username=username,
            query_text=query_text,
            authenticate_callback=self._authenticate_arcgis_login,
            sso_authenticate_callback=self._authenticate_arcgis_sso_login,
            sign_out_callback=self.sign_out_arcgis,
            show_query_input=load_feature_layers,
            oauth_client_id=oauth_client_id,
        )
        if not login_result:
            return None

        controller.arcgis_session = login_result
        controller.update_arcgis_status_label()
        if not load_feature_layers:
            return login_result
        try:
            layers = self._run_with_progress_dialog(
                "ArcGIS Online",
                "Loading hosted feature layers...",
                lambda status_callback: self._get_arcgis_editable_layers(
                    login_result["gis"],
                    query_text=login_result.get("query_text", ""),
                    status_callback=status_callback,
                ),
            )
        except Exception as exc:
            messagebox.showerror("ArcGIS Online", f"Unable to load hosted feature layers: {exc}")
            controller.arcgis_session = None
            controller.update_arcgis_status_label()
            return None

        controller.arcgis_layer_cache = {
            "portal_url": login_result.get("portal_url"),
            "username": login_result.get("username"),
            "query_text": login_result.get("query_text", ""),
            "layers": layers,
        }
        return controller.arcgis_session

    def _get_arcgis_editable_layers(self, gis, query_text="", status_callback=None):
        editable_layers = []
        user = gis.users.me
        normalized_query = str(query_text or "").strip().lower()
        unique_items = {}

        # 1) Owned items (owner always has edit rights on their own content)
        try:
            owned_items = list(user.items(max_items=-1) or [])
        except Exception:
            try:
                owned_items = list(user.items() or [])
            except Exception:
                owned_items = []
        for item in owned_items:
            item_id = str(getattr(item, "id", "") or "").strip()
            if item_id:
                unique_items[item_id] = item

        # 2) Group items (hydrate groups first; group refs may not include full metadata)
        # We keep the scope to the user's groups, then apply edit-capability filtering.
        group_count = 0
        try:
            group_refs = list(user.groups or [])
        except Exception:
            group_refs = []
        for group_ref in group_refs:
            group_count += 1
            try:
                group_id = str(getattr(group_ref, "id", "") or "").strip()
            except Exception:
                group_id = ""
            group = group_ref
            if group_id:
                try:
                    hydrated_group = gis.groups.get(group_id)
                    if hydrated_group is not None:
                        group = hydrated_group
                except Exception:
                    pass
            try:
                group_items = list(group.content(max_items=-1) or [])
            except Exception:
                try:
                    group_items = list(group.content() or [])
                except Exception:
                    group_items = []
            for item in group_items:
                item_id = str(getattr(item, "id", "") or "").strip()
                if item_id:
                    unique_items[item_id] = item

        items = list(unique_items.values())

        # 3) Keep feature-service style items that advertise edit capabilities.
        editable_items = []
        for item in items:
            item_type = str(getattr(item, "type", "") or "").strip().lower()
            if "feature service" not in item_type and "feature layer collection" not in item_type:
                continue

            capability_text = ""
            try:
                item_data = item.get_data()
            except Exception:
                item_data = {}
            if isinstance(item_data, dict):
                capability_text = str(item_data.get("capabilities", "") or "")
                if not capability_text:
                    try:
                        service_data = item_data.get("serviceData", {})
                        if isinstance(service_data, dict):
                            capability_text = str(service_data.get("capabilities", "") or "")
                    except Exception:
                        pass

            if not capability_text:
                try:
                    service_capabilities = []
                    for layer in list(item.layers or []):
                        try:
                            layer_caps = str(getattr(layer.properties, "capabilities", "") or "")
                        except Exception:
                            layer_caps = ""
                        if layer_caps:
                            service_capabilities.append(layer_caps)
                    capability_text = ",".join(service_capabilities)
                except Exception:
                    capability_text = ""

            normalized_caps = capability_text.lower()
            if any(token in normalized_caps for token in ("create", "delete", "update", "editing")):
                editable_items.append(item)

        items = editable_items

        # 4) Optional free-text filter against common searchable fields.
        if normalized_query:
            filtered_items = []
            for item in items:
                searchable_text = " ".join(
                    [
                        str(getattr(item, "title", "") or ""),
                        str(getattr(item, "id", "") or ""),
                        str(getattr(item, "type", "") or ""),
                    ]
                ).lower()
                if normalized_query in searchable_text:
                    filtered_items.append(item)
            items = filtered_items

        self._set_arcgis_status(
            status_callback,
            (
                f"Collected {len(unique_items)} unique items "
                f"(owned + groups: {group_count} groups). "
                f"Using {len(items)} editable feature-service items after capability/query filters."
            ),
        )

        for item in items:
            try:
                layers = list(item.layers or [])
            except Exception:
                layers = []
            self._set_arcgis_status(
                status_callback,
                f"Item '{item.title}' ({item.id}) has {len(layers)} layers.",
            )
            for layer in layers:
                try:
                    capabilities = getattr(layer.properties, "capabilities", "") or ""
                    geometry_type = getattr(layer.properties, "geometryType", "") or ""
                except Exception:
                    capabilities = ""
                    geometry_type = ""
                layer_name = getattr(layer.properties, "name", None) or layer.url.split("/")[-1]
                self._set_arcgis_status(
                    status_callback,
                    f"Layer '{layer_name}' capabilities='{capabilities}' geometry='{geometry_type}'.",
                )
                if "Editing" not in capabilities:
                    continue
                if "Polygon" not in geometry_type:
                    continue
                item_label = f"{item.title} ({item.id})"
                editable_layers.append(
                    {
                        "item_label": item_label,
                        "item_title": item.title,
                        "item_id": item.id,
                        "layer_name": layer_name,
                        "layer": layer,
                        "geometry_type": geometry_type.replace("esriGeometry", ""),
                    }
                )
        return editable_layers

    def _should_use_arcgis_layer_cache(self, layer_cache, session):
        if not layer_cache:
            return False
        return (
            layer_cache.get("portal_url") == session.get("portal_url")
            and layer_cache.get("username") == session.get("username")
            and layer_cache.get("query_text", "") == session.get("query_text", "")
            and layer_cache.get("layers") is not None
        )

    def _get_arcgis_layer_epsg(self, layer):
        spatial_ref = None
        try:
            spatial_ref = getattr(layer.properties, "spatialReference", None)
        except Exception:
            spatial_ref = None
        if not spatial_ref:
            try:
                spatial_ref = layer.properties.extent.spatialReference
            except Exception:
                spatial_ref = None
        if spatial_ref:
            wkid = spatial_ref.get("wkid") or spatial_ref.get("latestWkid")
            if wkid:
                return str(wkid)
        return None

    def _resolve_arcgis_attribute_field(self, layer, image_name):
        try:
            fields = list(layer.properties.fields or [])
        except Exception:
            fields = []
        field_names = [field.get("name") for field in fields if field.get("name")]
        if "image_name" in field_names:
            return {"field_name": "image_name", "attributes": {"image_name": image_name}}

        text_fields = [
            field.get("name")
            for field in fields
            if field.get("type") == "esriFieldTypeString" and field.get("name")
        ]
        if not text_fields:
            return {"field_name": None, "attributes": {}}
        field_list = ", ".join(text_fields)
        chosen_field = simpledialog.askstring(
            "Attribute Field",
            f"Existing text fields: {field_list}\nEnter the field to store the image name (optional):",
        )
        if chosen_field and chosen_field in text_fields:
            return {"field_name": chosen_field, "attributes": {chosen_field: image_name}}
        if chosen_field and chosen_field not in text_fields:
            messagebox.showerror("Attribute Field", "Selected field does not exist on the layer.")
        return {"field_name": None, "attributes": {}}


    def _arcgis_field_value(self, field, key_name, default_value=None):
        if field is None:
            return default_value
        if isinstance(field, dict):
            return field.get(key_name, default_value)
        try:
            return getattr(field, key_name)
        except Exception:
            return default_value

    def _is_arcgis_field_editable(self, field, edit_field_info, include_object_id=False):
        field_name = str(self._arcgis_field_value(field, "name", "") or "").strip()
        if not field_name:
            return False

        field_type = str(self._arcgis_field_value(field, "type", "") or "")
        normalized_name = field_name.lower()

        if field_type == "esriFieldTypeGeometry":
            return False

        protected_editor_fields = {
            str(edit_field_info.get("creationDateField") or "").lower(),
            str(edit_field_info.get("creatorField") or "").lower(),
            str(edit_field_info.get("editDateField") or "").lower(),
            str(edit_field_info.get("editorField") or "").lower(),
        }
        protected_editor_fields.discard("")
        if normalized_name in protected_editor_fields:
            return False

        if field_type == "esriFieldTypeOID":
            return include_object_id and normalized_name == "objectid"
        if field_type == "esriFieldTypeGlobalID":
            return False

        editable_flag = self._arcgis_field_value(field, "editable", None)
        if editable_flag is None:
            return True
        return bool(editable_flag)

    def _get_arcgis_target_fields(self, layer, include_object_id=False):
        try:
            layer_fields = list(layer.properties.fields or [])
        except Exception:
            layer_fields = []
        try:
            edit_field_info = dict(getattr(layer.properties, "editFieldsInfo", {}) or {})
        except Exception:
            edit_field_info = {}

        filtered_fields = []
        for field in layer_fields:
            if not self._is_arcgis_field_editable(
                field,
                edit_field_info,
                include_object_id=include_object_id,
            ):
                continue
            field_name = self._arcgis_field_value(field, "name")
            field_type = str(self._arcgis_field_value(field, "type") or "").replace("esriFieldType", "")
            filtered_fields.append(
                {
                    "name": field_name,
                    "type": field_type,
                }
            )
        return filtered_fields

    def _collect_preferred_attribute_mapping(self, target_fields, source_attributes):
        mapping = {}
        source_lookup = {str(name).lower(): name for name in source_attributes.keys()}
        for field_info in target_fields:
            target_field_name = str(field_info.get("name") or "").strip()
            if not target_field_name:
                continue
            source_name = source_lookup.get(target_field_name.lower())
            if source_name:
                mapping[target_field_name] = source_name
        return mapping

    def _export_arcgis_features(self, payload, operation_mode="append", source_attributes=None):
        controller = self.controller
        prompt_login = False
        while True:
            session = self._connect_arcgis(force_prompt=prompt_login)
            if not session:
                return "retry_export_dialog"
            gis = session["gis"]
            layer_cache = getattr(controller, "arcgis_layer_cache", None)
            if self._should_use_arcgis_layer_cache(layer_cache, session):
                layers = layer_cache.get("layers", [])
                print("ArcGIS Online: Using cached editable layer list.")
            else:
                try:
                    layers = self._run_with_progress_dialog(
                        "ArcGIS Online",
                        "Loading hosted feature layers...",
                        lambda status_callback: self._get_arcgis_editable_layers(
                            gis,
                            query_text=session.get("query_text", ""),
                            status_callback=status_callback,
                        ),
                    )
                except Exception as exc:
                    messagebox.showerror("ArcGIS Online", f"Unable to load hosted feature layers: {exc}")
                    return "retry_export_dialog"
                if layers:
                    controller.arcgis_layer_cache = {
                        "portal_url": session.get("portal_url"),
                        "username": session.get("username"),
                        "query_text": session.get("query_text", ""),
                        "layers": layers,
                    }
            if layers:
                break
            messagebox.showerror(
                "ArcGIS Online",
                "No editable hosted polygon layers were found in your ArcGIS Online content.",
            )
            prompt_login = True

        portal_label = f"{session.get('portal_url', 'ArcGIS Online')} ({session.get('username', '')})"
        initial_filter_text = getattr(controller, "arcgis_layer_filter", "")
        selection = ArcGISLayerSelectionDialog.prompt(
            controller,
            portal_label,
            layers,
            initial_filter_text=initial_filter_text,
        )
        if not selection:
            return "retry_export_dialog"
        controller.arcgis_layer_filter = selection.get("filter_text", "")

        target_layer = selection["layer"]
        target_epsg = self._get_arcgis_layer_epsg(target_layer)
        if target_epsg and controller.projection_epsg:
            payload = transform_payload(payload, controller.projection_epsg, target_epsg)

        target_fields = self._get_arcgis_target_fields(target_layer, include_object_id=False)
        target_field_names = {str(field_info.get("name") or "") for field_info in target_fields}

        source_attributes = self._normalize_source_attributes(source_attributes)
        if "image_name" not in source_attributes and payload.get("image_name"):
            source_attributes["image_name"] = payload.get("image_name")

        source_aoi_values = {
            str(feature_payload.get("attributes", {}).get("aoi_type", "")).strip().lower()
            for feature_payload in payload.get("features", [])
            if feature_payload.get("attributes", {}).get("aoi_type") is not None
        }
        source_aoi_values.discard("")

        locked_field_assignments = {}
        if "aoi_type" in target_field_names:
            if len(source_aoi_values) == 1:
                single_aoi_value = next(iter(source_aoi_values))
                locked_field_assignments["aoi_type"] = {
                    "display_label": single_aoi_value,
                    "preview_value": single_aoi_value,
                }
            elif len(source_aoi_values) > 1:
                locked_field_assignments["aoi_type"] = {
                    "display_label": "assigned by feature type",
                    "preview_value": "custom/image per feature",
                }

        attribute_mapping = self._collect_preferred_attribute_mapping(target_fields, source_attributes)
        if operation_mode == "append":
            mapping_dialog_result = AppendFieldMappingDialog.prompt(
                controller,
                target_fields=target_fields,
                parsed_attributes=source_attributes,
                locked_field_assignments=locked_field_assignments,
                load_schema_callback=self._load_schema_and_parse_current_image_name,
            )
            if mapping_dialog_result is None:
                return "retry_export_dialog"
            attribute_mapping = mapping_dialog_result.get("mapping", {})
            manual_field_values = mapping_dialog_result.get("field_values", {})
            refreshed_source_attributes = self._normalize_source_attributes(
                mapping_dialog_result.get("parsed_attributes", {})
            )
            if refreshed_source_attributes:
                source_attributes = refreshed_source_attributes
        else:
            manual_field_values = {}

        from arcgis.features import Feature

        features = []
        spatial_ref = {"wkid": int(target_epsg)} if target_epsg and target_epsg.isdigit() else None
        for feature_payload in payload.get("features", []):
            ring = feature_payload.get("geometry", [])
            if not ring:
                continue
            geometry = {"rings": [ring]}
            if spatial_ref:
                geometry["spatialReference"] = spatial_ref

            feature_attributes = {}
            source_feature_attributes = dict(feature_payload.get("attributes", {}))
            if "image_name" in target_field_names and payload.get("image_name") is not None:
                feature_attributes["image_name"] = payload.get("image_name")
            if "aoi_type" in target_field_names:
                feature_attributes["aoi_type"] = source_feature_attributes.get("aoi_type")

            for target_field_name, source_field_name in attribute_mapping.items():
                if target_field_name not in target_field_names:
                    continue
                source_value = source_attributes.get(source_field_name)
                if source_value is None and source_field_name in source_feature_attributes:
                    source_value = source_feature_attributes.get(source_field_name)
                feature_attributes[target_field_name] = source_value

            for target_field_name, target_field_value in manual_field_values.items():
                if target_field_name not in target_field_names:
                    continue
                feature_attributes[target_field_name] = target_field_value

            feature = Feature(geometry=geometry, attributes=feature_attributes if feature_attributes else None)
            features.append(feature)

        if not features:
            messagebox.showerror("ArcGIS Online", "No features were prepared for upload.")
            return "retry_export_dialog"

        if operation_mode == "replace":
            return self._replace_arcgis_geometries(target_layer, payload, source_attributes, target_epsg)

        try:
            edit_result = self._run_with_progress_dialog(
                "ArcGIS Online",
                "Uploading features...",
                lambda status_callback: self._submit_arcgis_features(target_layer, features, status_callback),
            )
        except Exception as exc:
            controller.arcgis_layer_cache = None
            messagebox.showerror("ArcGIS Online", f"Upload failed: {exc}")
            return "retry_export_dialog"

        add_results = edit_result.get("addResults") if isinstance(edit_result, dict) else None
        if add_results and all(result.get("success") for result in add_results):
            messagebox.showinfo("ArcGIS Online", "Features uploaded successfully.")
            return "success"
        if isinstance(edit_result, dict) and edit_result.get("error"):
            controller.arcgis_layer_cache = None
            messagebox.showerror("ArcGIS Online", f"Upload failed: {edit_result['error']}")
            return "retry_export_dialog"
        controller.arcgis_layer_cache = None
        messagebox.showerror("ArcGIS Online", "Upload failed. Check ArcGIS Online for details.")
        return "retry_export_dialog"

    def _replace_arcgis_geometries(self, target_layer, payload, source_attributes, target_epsg):
        controller = self.controller
        if len(payload.get("features", [])) != 1:
            messagebox.showerror(
                "ArcGIS Online",
                "Replace geometry requires exactly one AOI geometry (custom AOI or image extent).",
            )
            return "retry_export_dialog"

        target_fields = self._get_arcgis_target_fields(target_layer, include_object_id=True)
        target_field_names = [str(field_info.get("name") or "") for field_info in target_fields if field_info.get("name")]
        if not target_field_names:
            messagebox.showerror("ArcGIS Online", "No eligible target fields are available for matching.")
            return "retry_export_dialog"

        source_attributes = self._normalize_source_attributes(source_attributes)
        for feature_payload in payload.get("features", []):
            feature_attributes = self._normalize_source_attributes(feature_payload.get("attributes", {}))
            for attribute_name, attribute_value in feature_attributes.items():
                if attribute_name not in source_attributes and attribute_value is not None:
                    source_attributes[attribute_name] = attribute_value

        source_field_names = sorted(source_attributes.keys())

        export_memory = getattr(controller, "export_options_memory", {}) or {}
        initial_target_field = export_memory.get("replace_target_field")
        initial_source_field = export_memory.get("replace_source_field")

        match_dialog_result = ReplaceGeometryMatchDialog.prompt(
            controller,
            target_fields=target_field_names,
            source_fields=source_field_names,
            source_values=source_attributes,
            initial_target_field=initial_target_field,
            initial_source_field=initial_source_field,
        )
        if not match_dialog_result:
            return "retry_export_dialog"

        target_field_name = match_dialog_result.get("target_field")
        source_field_name = match_dialog_result.get("source_field")
        match_value = match_dialog_result.get("match_value")

        if target_field_name in target_field_names:
            export_memory["replace_target_field"] = target_field_name
        if source_field_name in source_field_names:
            export_memory["replace_source_field"] = source_field_name
        controller.export_options_memory = export_memory

        safe_value = str(match_value).replace("'", "''")
        where_clause = f"{target_field_name} = '{safe_value}'"

        try:
            query_result = self._run_with_progress_dialog(
                "ArcGIS Online",
                "Searching for matching feature...",
                lambda status_callback: target_layer.query(where=where_clause, out_fields="*"),
            )
        except Exception as exc:
            messagebox.showerror("ArcGIS Online", f"Failed to query target records: {exc}")
            return "retry_export_dialog"

        matched_features = list(getattr(query_result, "features", []) or [])
        if not matched_features:
            messagebox.showerror("ArcGIS Online", "No matching record was found for the replacement criteria.")
            return "retry_export_dialog"

        selected_feature = matched_features[0]
        if len(matched_features) > 1:
            options = []
            for index, feature in enumerate(matched_features, start=1):
                object_id = feature.attributes.get("OBJECTID") or feature.attributes.get("FID") or index
                options.append(f"{index}. OBJECTID={object_id}")
            selected_index = simpledialog.askinteger(
                "ArcGIS Online",
                "Multiple matches were found. Enter the row number to replace:\n" + "\n".join(options[:20]),
                minvalue=1,
                maxvalue=len(matched_features),
            )
            if selected_index is None:
                return "retry_export_dialog"
            selected_feature = matched_features[selected_index - 1]

        replacement_ring = payload.get("features", [])[0].get("geometry", [])
        if not replacement_ring:
            messagebox.showerror("ArcGIS Online", "Replacement geometry is empty.")
            return "retry_export_dialog"

        spatial_reference = {"wkid": int(target_epsg)} if target_epsg and str(target_epsg).isdigit() else None
        new_geometry = {"rings": [replacement_ring]}
        if spatial_reference:
            new_geometry["spatialReference"] = spatial_reference
        selected_feature.geometry = new_geometry

        try:
            edit_result = self._run_with_progress_dialog(
                "ArcGIS Online",
                "Submitting geometry replacement...",
                lambda status_callback: target_layer.edit_features(updates=[selected_feature]),
            )
        except Exception as exc:
            messagebox.showerror("ArcGIS Online", f"Geometry replacement failed: {exc}")
            return "retry_export_dialog"

        update_results = edit_result.get("updateResults") if isinstance(edit_result, dict) else None
        if update_results and all(result.get("success") for result in update_results):
            messagebox.showinfo("ArcGIS Online", "Geometry replacement completed successfully.")
            return "success"

        if isinstance(edit_result, dict) and edit_result.get("error"):
            messagebox.showerror("ArcGIS Online", f"Geometry replacement failed: {edit_result['error']}")
            return "retry_export_dialog"

        messagebox.showerror("ArcGIS Online", "Geometry replacement did not complete successfully.")
        return "retry_export_dialog"

    def _submit_arcgis_features(self, target_layer, features, status_callback=None):
        self._set_arcgis_status(status_callback, "Submitting features to ArcGIS Online...")
        edit_result = target_layer.edit_features(adds=features)
        self._set_arcgis_status(status_callback, "Upload completed. Processing response...")
        return edit_result

    def _set_file_name_schema_menu_state(self):
        controller = self.controller
        menubar = getattr(controller, "menubar", None)
        attributes_menu = getattr(menubar, "attributes_menu", None)
        if attributes_menu is None:
            return
        menu_state = "normal" if getattr(controller, "file_name_schema", None) else "disabled"
        try:
            attributes_menu.entryconfigure("Clear File Name Schema", state=menu_state)
        except Exception:
            pass
        try:
            attributes_menu.entryconfigure("Set Output File Name Templates...", state=menu_state)
        except Exception:
            pass

    def _resolve_output_dialog_basename(self, output_key, image_name):
        default_base = os.path.splitext(os.path.basename(str(image_name or "")))[0]
        if not default_base:
            default_base = "georef_image"
        if not getattr(self.controller, "file_name_schema", None):
            return default_base
        overrides = getattr(self.controller, "output_name_overrides", {}) or {}
        template_text = str(overrides.get(output_key, "") or "").strip()
        if not template_text:
            return default_base
        parsed_attributes = self._parse_image_name_attributes(image_name)
        rendered_text, _missing_fields = OutputFileNameDefaultsDialog._render_template(
            template_text,
            parsed_attributes,
        )
        if not rendered_text:
            return default_base
        return rendered_text

    def _extract_file_name_schema_field_names(self):
        schema = getattr(self.controller, "file_name_schema", None)
        if not isinstance(schema, dict):
            return []
        schema_fields = schema.get("fields")
        if not isinstance(schema_fields, list):
            return []
        field_names = []
        for field_definition in schema_fields:
            if isinstance(field_definition, dict):
                field_name = str(
                    field_definition.get("name")
                    or field_definition.get("field")
                    or field_definition.get("attribute")
                    or field_definition.get("key")
                    or ""
                ).strip()
            else:
                field_name = str(field_definition or "").strip()
            if field_name:
                field_names.append(field_name)
        return field_names

    def configure_output_file_names(self):
        controller = self.controller
        if not getattr(controller, "file_name_schema", None):
            messagebox.showinfo(
                "Output File Name Templates",
                "Load a file name schema before configuring output file name templates.",
            )
            return False
        current_values = getattr(controller, "output_name_overrides", {}) or {}
        image_name = controller.current_image_display_name or controller.current_image_path or ""
        parsed_attributes = self._parse_image_name_attributes(image_name) if image_name else {}
        schema_field_names = self._extract_file_name_schema_field_names()
        result = OutputFileNameDefaultsDialog(
            controller,
            initial_values=current_values,
            available_fields=schema_field_names,
            parsed_attributes=parsed_attributes,
        ).result
        if result is None:
            return False
        controller.output_name_overrides = {
            "georef_json": str(result.get("georef_json", "") or "").strip(),
            "feature_export": str(result.get("feature_export", "") or "").strip(),
            "world_file": str(result.get("world_file", "") or "").strip(),
        }
        return True

    def _parse_image_name_attributes(self, image_name):
        controller = self.controller
        schema = getattr(controller, "file_name_schema", None)
        if not schema:
            return {}

        schema_fields = schema.get("fields")
        delimiter_value = schema.get("delimiter", "_")
        if not isinstance(schema_fields, list) or not schema_fields:
            return {}

        base_name = os.path.splitext(os.path.basename(str(image_name)))[0]
        if delimiter_value is None or delimiter_value == "":
            token_values = [base_name]
        else:
            token_values = base_name.split(str(delimiter_value))

        extracted_attributes = {}
        for field_index, field_definition in enumerate(schema_fields):
            field_name_text = ""
            token_index = field_index

            if isinstance(field_definition, dict):
                field_name_text = str(
                    field_definition.get("name")
                    or field_definition.get("field")
                    or field_definition.get("attribute")
                    or field_definition.get("key")
                    or ""
                ).strip()
                explicit_index = (
                    field_definition.get("index")
                    if "index" in field_definition
                    else field_definition.get("position")
                )
                if explicit_index is None:
                    explicit_index = field_definition.get("part")
                try:
                    if explicit_index is not None:
                        parsed_index = int(explicit_index)
                        token_index = parsed_index - 1 if parsed_index > 0 else parsed_index
                except Exception:
                    token_index = field_index
            else:
                field_name_text = str(field_definition).strip()

            if not field_name_text:
                continue

            if 0 <= token_index < len(token_values):
                extracted_attributes[field_name_text] = token_values[token_index]
            else:
                extracted_attributes[field_name_text] = None

        return extracted_attributes

    def _normalize_source_attributes(self, source_attributes):
        normalized_attributes = {}
        if not isinstance(source_attributes, dict):
            return normalized_attributes

        for attribute_name, attribute_value in source_attributes.items():
            if not isinstance(attribute_name, str):
                continue
            cleaned_name = attribute_name.strip()
            if not cleaned_name:
                continue

            cleaned_value = attribute_value
            if isinstance(attribute_value, dict):
                cleaned_value = (
                    attribute_value.get("value")
                    if "value" in attribute_value
                    else attribute_value.get("name", attribute_value)
                )
            normalized_attributes[cleaned_name] = cleaned_value

        return normalized_attributes

    def _load_schema_and_parse_current_image_name(self):
        if not self.load_file_name_schema():
            return None

        controller = self.controller
        image_name = controller.current_image_display_name
        if not image_name and controller.current_image_path:
            image_name = os.path.basename(controller.current_image_path)
        if not image_name:
            return {}
        return self._parse_image_name_attributes(image_name)

    def load_file_name_schema(self):
        controller = self.controller
        schema_path = filedialog.askopenfilename(
            title="Load File Name Schema",
            filetypes=[("JSON", "*.json"), ("All Files", "*.*")],
        )
        if not schema_path:
            return False

        try:
            with open(schema_path, "r", encoding="utf-8") as schema_file:
                loaded_schema = json.load(schema_file)
        except Exception as exc:
            messagebox.showerror("Load File Name Schema", f"Unable to read schema file:\n{exc}")
            return False

        if not isinstance(loaded_schema, dict):
            messagebox.showerror("Load File Name Schema", "Schema must be a JSON object.")
            return False

        schema_fields = loaded_schema.get("fields")
        if not isinstance(schema_fields, list) or not schema_fields:
            messagebox.showerror(
                "Load File Name Schema",
                "Schema JSON must include a non-empty 'fields' array.",
            )
            return False

        normalized_fields = []
        for field_definition in schema_fields:
            if isinstance(field_definition, dict):
                cleaned_name = str(
                    field_definition.get("name")
                    or field_definition.get("field")
                    or field_definition.get("attribute")
                    or field_definition.get("key")
                    or ""
                ).strip()
                if not cleaned_name:
                    continue
                normalized_field_definition = dict(field_definition)
                normalized_field_definition["name"] = cleaned_name
                normalized_fields.append(normalized_field_definition)
                continue

            cleaned_name = str(field_definition).strip()
            if cleaned_name:
                normalized_fields.append(cleaned_name)

        if not normalized_fields:
            messagebox.showerror("Load File Name Schema", "Schema fields cannot all be blank.")
            return False

        loaded_schema["fields"] = normalized_fields
        loaded_schema["delimiter"] = str(loaded_schema.get("delimiter", "_"))
        controller.file_name_schema = loaded_schema
        controller.file_name_schema_path = schema_path
        controller.output_name_overrides = {
            "georef_json": "",
            "feature_export": "",
            "world_file": "",
        }
        self._set_file_name_schema_menu_state()
        messagebox.showinfo(
            "Load File Name Schema",
            f"Loaded schema with {len(normalized_fields)} fields from:\n{os.path.basename(schema_path)}",
        )
        return True

    def clear_file_name_schema(self):
        controller = self.controller
        if not getattr(controller, "file_name_schema", None):
            return False
        controller.file_name_schema = None
        controller.file_name_schema_path = None
        controller.output_name_overrides = {
            "georef_json": "",
            "feature_export": "",
            "world_file": "",
        }
        self._set_file_name_schema_menu_state()
        messagebox.showinfo("File Name Schema", "Loaded file name schema cleared.")
        return True

    def export_world_file(self):
        controller = self.controller
        if not self._validate_worldfile_requirements():
            return
        display_name = controller.current_image_display_name
        worldfile_extension = self._resolve_worldfile_extension(display_name, controller.current_image_path)
        initial_name = self._build_worldfile_initial_name(
            display_name,
            controller.current_image_path,
            worldfile_extension,
        )
        default_worldfile_base = self._resolve_output_dialog_basename("world_file", display_name)
        if default_worldfile_base:
            initial_name = f"{default_worldfile_base}.{worldfile_extension}"
        output_path = filedialog.asksaveasfilename(
            title="Export World File",
            defaultextension=f".{worldfile_extension}",
            filetypes=[(f"World File (*.{worldfile_extension})", f"*.{worldfile_extension}"), ("All Files", "*.*")],
            initialfile=initial_name,
            confirmoverwrite=False,
        )
        if not output_path:
            return
        try:
            write_worldfile(
                controller.affine_matrix,
                controller.translation_vector,
                output_path=output_path,
                extension=worldfile_extension,
            )
        except Exception as exc:
            messagebox.showerror("Export World File", f"Failed to export world file:\n{exc}")
            return
        messagebox.showinfo("Export World File", "World file exported successfully.")

    def export_vector_features(self):
        controller = self.controller
        if not controller.zoom_widget:
            messagebox.showerror("Export Vector Features", "Open an image before exporting vector features.")
            return False
        has_standard_gcps = len(controller.ref_points) >= 3
        synthetic_ctr = getattr(controller, "synthetic_control_points", None)
        has_synthetic = synthetic_ctr is not None and all(
            synthetic_ctr.get(key) for key in ("P1_img", "P2_img", "P3_img", "P1_map", "P2_map", "P3_map")
        )
        if not has_standard_gcps and not has_synthetic:
            messagebox.showerror(
                "Export Vector Features",
                "Define at least three ground control points or compute a synthetic solution before exporting.",
            )
            return False
        if controller.affine_matrix is None or controller.translation_vector is None:
            controller.update_georef_inputs()
        if controller.affine_matrix is None or controller.translation_vector is None:
            messagebox.showerror("Export Vector Features", "A valid georeferencing solution is required for export.")
            return False

        has_custom_aoi = self._has_custom_aoi()
        export_options_memory = getattr(controller, "export_options_memory", None)
        dialog_result = ExportVectorFeaturesDialog.prompt(
            controller,
            has_custom_aoi=has_custom_aoi,
            initial_options=export_options_memory,
        )
        if not dialog_result:
            return False
        if not dialog_result["include_custom_aoi"] and not dialog_result["include_image_extent"]:
            messagebox.showerror("Export Vector Features", "Select at least one AOI option to export.")
            return False

        if dialog_result["include_custom_aoi"] and not has_custom_aoi:
            messagebox.showerror("Export Vector Features", "No custom AOI is available to export.")
            return False

        if export_options_memory is None:
            export_options_memory = {
                "format": EXPORT_FORMATS[0],
                "include_custom_aoi": True,
                "include_image_extent": True,
                "operation_mode": "append",
                "replace_target_field": None,
                "replace_source_field": None,
            }
        export_options_memory["format"] = dialog_result["format"]
        if has_custom_aoi:
            export_options_memory["include_custom_aoi"] = dialog_result["include_custom_aoi"]
        export_options_memory["include_image_extent"] = dialog_result["include_image_extent"]
        export_options_memory["operation_mode"] = dialog_result.get("operation_mode", "append")
        controller.export_options_memory = export_options_memory

        image_name = controller.current_image_display_name
        if not image_name and controller.current_image_path:
            image_name = os.path.basename(controller.current_image_path)
        image_name = image_name or "georef_image"

        custom_aoi_coords = None
        if dialog_result["include_custom_aoi"]:
            custom_aoi_coords = getattr(controller, "area_of_interest_map_coords", []) or None
            if not custom_aoi_coords or any(pt is None for pt in custom_aoi_coords):
                messagebox.showerror("Export Vector Features", "Custom AOI map coordinates are not available.")
                return False

        image_extent_coords = None
        if dialog_result["include_image_extent"]:
            image_extent_coords = calculate_image_extent_coords(
                controller.affine_matrix,
                controller.translation_vector,
                controller.zoom_widget.imwidth,
                controller.zoom_widget.imheight,
            )

        payload = build_feature_export_payload(
            image_name=image_name,
            epsg_code=controller.projection_epsg,
            custom_aoi_coords=custom_aoi_coords,
            image_extent_coords=image_extent_coords,
        )
        if not payload.get("features"):
            messagebox.showerror("Export Vector Features", "No features were prepared for export.")
            return False

        source_schema_attributes = self._parse_image_name_attributes(image_name)
        if source_schema_attributes:
            for feature_payload in payload.get("features", []):
                feature_attributes = feature_payload.setdefault("attributes", {})
                for field_name, field_value in source_schema_attributes.items():
                    feature_attributes[field_name] = field_value

        output_format = dialog_result["format"]
        operation_mode = dialog_result.get("operation_mode", "append")
        default_export_base = self._resolve_output_dialog_basename("feature_export", image_name)
        if output_format == "ArcGIS Online Hosted Feature Layer" and operation_mode == "new":
            messagebox.showerror(
                "Export Vector Features",
                "ArcGIS Online currently supports append or replace operations only.",
            )
            return False

        if output_format == "ArcGIS Online Hosted Feature Layer":
            arcgis_result = self._export_arcgis_features(payload, operation_mode=operation_mode, source_attributes=source_schema_attributes)
            if arcgis_result == "retry_export_dialog":
                return self.export_vector_features()
            return arcgis_result == "success"
        filetypes = {
            "GeoJSON": [("GeoJSON", "*.geojson"), ("JSON", "*.json"), ("All Files", "*.*")],
            "KML/KMZ": [("KML", "*.kml"), ("KMZ", "*.kmz"), ("All Files", "*.*")],
            "Shapefile": [("Shapefile", "*.shp"), ("All Files", "*.*")],
            "OGC GeoPackage": [("GeoPackage", "*.gpkg"), ("All Files", "*.*")],
            "File Geodatabase feature class": [("File Geodatabase", "*.gdb"), ("All Files", "*.*")],
        }
        default_extensions = {
            "GeoJSON": ".geojson",
            "KML/KMZ": ".kml",
            "Shapefile": ".shp",
            "OGC GeoPackage": ".gpkg",
            "File Geodatabase feature class": ".gdb",
        }
        output_path = None
        if output_format == "File Geodatabase feature class":
            output_path = filedialog.askdirectory(
                title="Select File Geodatabase",
                mustexist=True,
            )
            if not output_path:
                return False
        elif output_format == "OGC GeoPackage":
            output_path = filedialog.asksaveasfilename(
                title="Export GeoPackage",
                defaultextension=default_extensions.get(output_format, ""),
                filetypes=filetypes.get(output_format, [("All Files", "*.*")]),
                initialfile=default_export_base,
                confirmoverwrite=False,
            )
            if not output_path:
                return False
        else:
            output_path = filedialog.asksaveasfilename(
                title="Export Vector Features",
                defaultextension=default_extensions.get(output_format, ""),
                filetypes=filetypes.get(output_format, [("All Files", "*.*")]),
                initialfile=default_export_base,
                confirmoverwrite=False,
            )
            if not output_path:
                return False

        append_mode = operation_mode == "append"
        replace_mode = operation_mode == "replace"
        attribute_field = None
        layer_name_override = None

        if replace_mode:
            messagebox.showerror(
                "Export Vector Features",
                "Replace geometry is currently available for ArcGIS Online targets in this phase.",
            )
            return False

        if output_format == "File Geodatabase feature class":
            if not output_path.lower().endswith(".gdb"):
                messagebox.showerror("Export Vector Features", "Select a valid File Geodatabase folder.")
                return False
            gdb_tree = list_gdb_layer_tree(output_path)
            if gdb_tree.get("error") == "permission_denied":
                messagebox.showerror(
                    "Export Vector Features",
                    "Unable to open the File Geodatabase. Check file permissions and try again.",
                )
                return False
            if gdb_tree.get("error") == "open_failed":
                messagebox.showerror(
                    "Export Vector Features",
                    "Unable to open the File Geodatabase. It may be empty or contain empty feature datasets.",
                )
                return False
            if gdb_tree.get("empty"):
                messagebox.showinfo(
                    "Export Vector Features",
                    "The File Geodatabase appears to be empty. Select a target group and enter a new name to create a feature class.",
                )
            selection = LayerSelectionDialog.prompt(
                controller,
                os.path.basename(output_path),
                tree_data=gdb_tree,
            )
            if not selection:
                return False
            if selection["mode"] == "append":
                layer_name_override = selection["layer_path"]
                if operation_mode == "new":
                    messagebox.showerror("Export Vector Features", "Operation is set to New; choose a new feature class name.")
                    return False
                append_mode = True
            else:
                if operation_mode == "append":
                    messagebox.showerror("Export Vector Features", "Operation is set to Append; select an existing feature class.")
                    return False
                group_path = selection.get("group_path", "")
                layer_name_override = f"{group_path}/{selection['layer_name']}" if group_path else selection["layer_name"]
            output_path = f"{output_path}|{layer_name_override}"

        if output_format == "OGC GeoPackage":
            if os.path.exists(output_path):
                if append_mode:
                    gpkg_layers = list_gpkg_layers(output_path)
                    selection = LayerSelectionDialog.prompt(
                        controller,
                        os.path.basename(output_path),
                        flat_layers=gpkg_layers,
                    )
                    if not selection:
                        return False
                    if selection["mode"] != "append":
                        messagebox.showerror("Export Vector Features", "Append requires selecting an existing layer.")
                        return False
                    layer_name_override = selection["layer_path"]
                    output_path = f"{output_path}|{layer_name_override}"
                else:
                    overwrite_choice = messagebox.askyesnocancel(
                        "GeoPackage Exists",
                        (
                            "The GeoPackage already exists.\n\n"
                            "Yes: Overwrite existing GeoPackage\n"
                            "No: Keep the existing file and return to export settings"
                        ),
                    )
                    if overwrite_choice is None or not overwrite_choice:
                        return False
                    try:
                        os.remove(output_path)
                    except Exception:
                        messagebox.showerror(
                            "Export Vector Features",
                            "Unable to remove the existing GeoPackage. Check file permissions and try again.",
                        )
                        return False
            if not append_mode:
                layer_name_override = os.path.splitext(os.path.basename(output_path))[0]
                output_path = f"{output_path}|{layer_name_override}"

        if output_format == "Shapefile" and os.path.exists(output_path):
            if append_mode:
                append_mode = True
            else:
                if not self._remove_shapefile_components(output_path):
                    messagebox.showerror(
                        "Export Vector Features",
                        "Unable to remove the existing shapefile. Check file permissions and try again.",
                    )
                    return False

        if output_format in {"GeoJSON", "KML/KMZ"} and os.path.exists(output_path):
            overwrite = messagebox.askyesno(
                "Overwrite Export",
                f"The file '{output_path}' already exists. Overwrite it?",
            )
            if not overwrite:
                return False

        layer_name_for_fields = None
        attribute_mapping = None
        if append_mode:
            source_field_names = sorted(
                {
                    attribute_name
                    for feature_payload in payload.get("features", [])
                    for attribute_name in feature_payload.get("attributes", {}).keys()
                }
            )
            if "|" in output_path:
                layer_name_for_fields = output_path.split("|", 1)[1]
            elif output_format == "Shapefile":
                layer_name_for_fields = os.path.splitext(os.path.basename(output_path))[0]
            if layer_name_for_fields:
                field_names = list_layer_fields(output_path, output_format, layer_name_for_fields)
                if field_names:
                    ignored_field_names = {
                        "shape",
                        "shape_length",
                        "shape_area",
                        "geometry",
                        "created_user",
                        "created_date",
                        "last_edited_user",
                        "last_edited_date",
                    }
                    editable_field_names = []
                    for field_name in field_names:
                        normalized_field_name = str(field_name).strip().lower()
                        if normalized_field_name in ignored_field_names:
                            continue
                        if normalized_field_name.startswith("gdb_"):
                            continue
                        editable_field_names.append(field_name)

                    target_fields = [{"name": field_name, "type": ""} for field_name in editable_field_names]
                    mapping_result = AppendFieldMappingDialog.prompt(
                        controller,
                        target_fields=target_fields,
                        parsed_attributes=source_schema_attributes,
                        load_schema_callback=self._load_schema_and_parse_current_image_name,
                    )
                    if mapping_result is None:
                        return False
                    attribute_mapping = mapping_result.get("mapping", {})
                    manual_field_values = mapping_result.get("field_values", {})
                    refreshed_source_attributes = self._normalize_source_attributes(
                        mapping_result.get("parsed_attributes", {})
                    )
                    if refreshed_source_attributes:
                        source_schema_attributes = refreshed_source_attributes
                        for feature_payload in payload.get("features", []):
                            feature_attributes = feature_payload.setdefault("attributes", {})
                            for field_name, field_value in source_schema_attributes.items():
                                feature_attributes[field_name] = field_value
                    if manual_field_values:
                        for feature_payload in payload.get("features", []):
                            feature_attributes = feature_payload.setdefault("attributes", {})
                            for target_field_name, target_field_value in manual_field_values.items():
                                feature_attributes[target_field_name] = target_field_value
                target_epsg = get_layer_epsg(output_path, output_format, layer_name_for_fields)
                if target_epsg and controller.projection_epsg and target_epsg != controller.projection_epsg:
                    payload = transform_payload(payload, controller.projection_epsg, target_epsg)

        export_result = export_features(
            payload,
            output_path,
            output_format,
            append=append_mode,
            attribute_field=attribute_field,
            attribute_mapping=attribute_mapping,
        )
        if export_result.get("success"):
            messagebox.showinfo("Export Vector Features", export_result.get("message", "Export completed."))
            return True

        messagebox.showerror(
            "Export Vector Features",
            export_result.get("message", "Export failed. See console for details."),
        )
        return False

    def save_georef_info(self):
        controller = self.controller
        has_standard_gcps = bool(controller.ref_points)
        synthetic_ctr = getattr(controller, "synthetic_control_points", None)
        has_synthetic = synthetic_ctr is not None and all(
            synthetic_ctr.get(key) for key in ("P1_img", "P2_img", "P3_img", "P1_map", "P2_map", "P3_map")
        )
        if not has_standard_gcps and not has_synthetic:
            messagebox.showerror("Error", "No control points available to save.")
            return False

        def _serialize_point(point):
            if not point:
                return None
            return [float(point[0]), float(point[1])]

        def _serialize_points(points):
            return [[float(pt[0]), float(pt[1])] for pt in points] if points else []

        def _serialize_matrix(matrix):
            if matrix is None:
                return None
            return [
                [float(matrix[0, 0]), float(matrix[0, 1])],
                [float(matrix[1, 0]), float(matrix[1, 1])],
            ]

        def _serialize_translation(vector):
            if vector is None:
                return None
            return [float(vector[0]), float(vector[1])]

        initial_name = self._resolve_output_dialog_basename(
            "georef_json",
            controller.current_image_display_name or controller.current_image_path,
        )

        filename = filedialog.asksaveasfilename(
            title="Save Georeferencing Info",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json"), ("Text Files", "*.txt"), ("All Files", "*.*")],
            initialfile=initial_name,
        )
        if not filename:
            return False
        try:
            zoom_widget = getattr(controller, "zoom_widget", None)
            image_width = int(zoom_widget.imwidth) if zoom_widget else None
            image_height = int(zoom_widget.imheight) if zoom_widget else None
            gcp_table_rows = []
            if getattr(controller, "gcp_table_panel", None):
                gcp_table_rows = controller.gcp_table_panel.get_all_gcps()
            synthetic_points = {}
            if synthetic_ctr:
                for key, value in synthetic_ctr.items():
                    if isinstance(value, (list, tuple)) and len(value) == 2:
                        synthetic_points[key] = _serialize_point(value)
                    else:
                        synthetic_points[key] = value
            georef_payload = {
                "application": "SimpleGeorefGUI",
                "image": {
                    "path": controller.current_image_path,
                    "display_name": controller.current_image_display_name,
                    "width": image_width,
                    "height": image_height,
                },
                "projection": {
                    "epsg": controller.projection_epsg,
                    "name": controller.projection_value,
                    "units": controller.projection_units,
                },
                "georef_mode": controller.georef_mode,
                "solution_method": controller.georef_solution_method,
                "affine_matrix": _serialize_matrix(controller.affine_matrix),
                "translation_vector": _serialize_translation(controller.translation_vector),
                "gcps": gcp_table_rows,
                "synthetic_control_points": synthetic_points,
                "scale": {
                    "scale_line_points": _serialize_points(controller.scale_line_points),
                    "image_scale_distance": controller.Dm_scale,
                    "scale_value": controller.scale_value,
                    "map_units_per_pixel": controller.map_units_per_pixel,
                },
                "azimuth": {
                    "reference": {
                        "pixel": _serialize_point(
                            controller.azimuth_reference.get("pixel") if controller.azimuth_reference else None
                        ),
                        "map": _serialize_point(
                            controller.azimuth_reference.get("map") if controller.azimuth_reference else None
                        ),
                    },
                    "line_points": _serialize_points(controller.azimuth_line_points),
                    "type": controller.azimuth_type,
                    "inputs": controller.azimuth_inputs,
                },
                "area_of_interest": {
                    "image_points": _serialize_points(controller.area_of_interest_points),
                    "map_points": _serialize_points(controller.area_of_interest_map_coords),
                },
            }
            with open(filename, "w", encoding="utf-8") as outfile:
                json.dump(georef_payload, outfile, indent=2)
            messagebox.showinfo("Save", "Georeferencing info saved successfully.")
            return True
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to save file: {exc}")
            return False

    def load_georef_info(self):
        controller = self.controller
        if not getattr(controller, "zoom_widget", None):
            messagebox.showerror("Load Georeferencing Info", "Open an image before loading georeferencing info.")
            return False

        filename = filedialog.askopenfilename(
            title="Load Georeferencing Info",
            filetypes=[("JSON Files", "*.json"), ("Text Files", "*.txt"), ("All Files", "*.*")]
        )
        if not filename:
            return False

        try:
            with open(filename, "r", encoding="utf-8") as infile:
                georef_payload = json.load(infile)
        except Exception as exc:
            messagebox.showerror("Load Georeferencing Info", f"Failed to read file: {exc}")
            return False

        if not isinstance(georef_payload, dict):
            messagebox.showerror("Load Georeferencing Info", "The selected file is not a valid georeferencing JSON object.")
            return False

        image_payload = georef_payload.get("image") or {}
        loaded_image_width = image_payload.get("width")
        loaded_image_height = image_payload.get("height")
        current_image_width = int(controller.zoom_widget.imwidth)
        current_image_height = int(controller.zoom_widget.imheight)
        if (
            isinstance(loaded_image_width, (int, float))
            and isinstance(loaded_image_height, (int, float))
            and (
                int(loaded_image_width) != current_image_width
                or int(loaded_image_height) != current_image_height
            )
        ):
            apply_anyway = messagebox.askyesno(
                "Image Dimensions Do Not Match",
                (
                    "The georeferencing JSON was saved from an image with dimensions "
                    f"{int(loaded_image_width)}x{int(loaded_image_height)}, but the current image is "
                    f"{current_image_width}x{current_image_height}.\n\n"
                    "Applying these control points may be invalid. Continue anyway?"
                ),
            )
            if not apply_anyway:
                return False

        projection_payload = georef_payload.get("projection") or {}
        controller.projection_epsg = projection_payload.get("epsg")
        controller.projection_value = projection_payload.get("name")
        controller.projection_units = projection_payload.get("units")

        scale_payload = georef_payload.get("scale") or {}
        controller.scale_line_points = self._deserialize_points(scale_payload.get("scale_line_points"))
        controller.Dm_scale = scale_payload.get("image_scale_distance")
        controller.scale_value = scale_payload.get("scale_value")
        controller.map_units_per_pixel = scale_payload.get("map_units_per_pixel")

        azimuth_payload = georef_payload.get("azimuth") or {}
        azimuth_reference_payload = azimuth_payload.get("reference") or {}
        controller.azimuth_reference = {
            "pixel": self._deserialize_point(azimuth_reference_payload.get("pixel")),
            "map": self._deserialize_point(azimuth_reference_payload.get("map")),
        }
        if not controller.azimuth_reference["pixel"] and not controller.azimuth_reference["map"]:
            controller.azimuth_reference = None
        controller.azimuth_line_points = self._deserialize_points(azimuth_payload.get("line_points"))
        controller.azimuth_type = azimuth_payload.get("type")
        controller.azimuth_inputs = azimuth_payload.get("inputs")

        area_payload = georef_payload.get("area_of_interest") or {}
        controller.area_of_interest_points = self._deserialize_points(area_payload.get("image_points"))
        controller.area_of_interest_map_coords = self._deserialize_points(area_payload.get("map_points"))

        saved_gcps = georef_payload.get("gcps") or []
        parsed_reference_points = []
        if controller.gcp_table_panel:
            controller.gcp_table_panel.clear_rows()
        for row_index, gcp_entry in enumerate(saved_gcps, start=1):
            if not isinstance(gcp_entry, dict):
                continue
            try:
                image_i = float(gcp_entry.get("image_i"))
                image_j = float(gcp_entry.get("image_j"))
                map_x = float(gcp_entry.get("map_x"))
                map_y = float(gcp_entry.get("map_y"))
            except Exception:
                continue
            parsed_reference_points.append((image_i, image_j, map_x, map_y))
            if controller.gcp_table_panel:
                controller.gcp_table_panel.add_gcp_row(
                    row_index,
                    image_i,
                    image_j,
                    map_x,
                    map_y,
                    enabled=bool(gcp_entry.get("enabled", True)),
                )
        controller.ref_points = parsed_reference_points

        synthetic_payload = georef_payload.get("synthetic_control_points") or {}
        parsed_synthetic_points = {}
        if isinstance(synthetic_payload, dict):
            for point_key in ("P1_img", "P2_img", "P3_img", "P1_map", "P2_map", "P3_map"):
                parsed_synthetic_points[point_key] = self._deserialize_point(synthetic_payload.get(point_key))
            for key, value in synthetic_payload.items():
                if key not in parsed_synthetic_points:
                    parsed_synthetic_points[key] = value
        controller.synthetic_control_points = parsed_synthetic_points or None

        saved_mode = georef_payload.get("georef_mode")
        if saved_mode in {"standard", "synthetic"}:
            controller.georef_mode = saved_mode
        else:
            controller.georef_mode = "standard"

        saved_solution_method = georef_payload.get("solution_method")
        if saved_solution_method in {"standard", "least_squares", "synthetic"}:
            controller.georef_solution_method = saved_solution_method
        else:
            controller.georef_solution_method = None

        controller.update_gcp_table_units()
        controller.update_georef_inputs()
        controller.update_area_of_interest_map_coords()
        controller.update_info_label()
        self._refresh_overlay_graphics()

        messagebox.showinfo("Load Georeferencing Info", "Georeferencing info loaded successfully.")
        return True

    @staticmethod
    def _deserialize_point(point_data):
        if not isinstance(point_data, (list, tuple)) or len(point_data) != 2:
            return None
        try:
            return float(point_data[0]), float(point_data[1])
        except Exception:
            return None

    def _deserialize_points(self, points_data):
        if not isinstance(points_data, list):
            return []
        points = []
        for point_data in points_data:
            point_value = self._deserialize_point(point_data)
            if point_value is None:
                continue
            points.append(point_value)
        return points

    def _preflight_web_tile_publish(self, gis, options, status_callback=None):
        """Validate a tile publication before local caching or ArcGIS item creation."""
        if options["operation_mode"] == "replace_existing":
            self._set_arcgis_status(
                status_callback,
                "Checking the replacement target and its cache jobs...",
            )
            target_item = gis.content.get(options["replace_target_id"])
            username = str(getattr(gis.users.me, "username", "") or "")
            if not is_owned_hosted_tile_layer(target_item, username):
                raise ValueError(
                    "The selected replacement target is no longer an owned hosted raster "
                    "tile layer. Choose another target."
                )
            validate_arcgis_online_tiling_scheme(gis, target_item)
            active_jobs = get_active_tile_cache_jobs(gis, target_item)
            if active_jobs:
                statuses = ", ".join(
                    job["status"] or job["id"] or "unknown"
                    for job in active_jobs
                )
                raise TileCacheBusyError(
                    "The selected production layer has active tile cache work "
                    f"({statuses}). No package or hosted layer was created."
                )

        names_to_check = [options["service_name"]]
        if options["operation_mode"] == "replace_existing":
            names_to_check.append(options["archive_service_name"])
        self._set_arcgis_status(
            status_callback,
            "Checking whether the service names are available...",
        )
        unavailable_names = [
            service_name
            for service_name in names_to_check
            if not gis.content.is_service_name_available(service_name, "Map Service")
        ]
        if unavailable_names:
            raise ValueError(
                "The following service name is already in use: "
                + ", ".join(unavailable_names)
                + ". Choose a different name."
            )
        return True

    def _publish_web_tile_worker(self, gis, arcpy_module, options, status_callback=None):
        package_item = None
        with tempfile.TemporaryDirectory(prefix="simple_georef_tiles_") as workspace:
            source_geotiff = os.path.join(workspace, "source_georeferenced.tif")
            self._set_arcgis_status(status_callback, "Preparing a temporary georeferenced TIFF...")
            self._write_georeferenced_tiff(source_geotiff)

            package_path = build_web_mercator_tile_package(
                arcpy_module,
                source_geotiff,
                workspace,
                options["service_name"],
                options["min_level"],
                options["max_level"],
                resampling=options["resampling"],
                status_callback=lambda message: self._set_arcgis_status(status_callback, message),
            )

            self._set_arcgis_status(status_callback, "Uploading the TPKX tile package...")
            package_item = add_tile_package(gis, package_path, options)
            package_item_id = str(getattr(package_item, "id", "") or "")

            self._set_arcgis_status(status_callback, "Publishing the hosted web tile layer...")
            try:
                update_layer_item = publish_tile_package(package_item, options)
            except Exception as exc:
                item_note = f" (uploaded package item {package_item_id})" if package_item_id else ""
                raise RuntimeError(
                    f"The tile package uploaded successfully{item_note}, but publishing failed: {exc}"
                ) from exc

            published_item_id = str(getattr(update_layer_item, "id", "") or "")
            self._set_arcgis_status(
                status_callback,
                "Waiting for the published tile layer's cache job to finish...",
            )
            try:
                wait_for_tile_cache_idle(
                    gis,
                    update_layer_item,
                    status_callback=lambda message: self._set_arcgis_status(
                        status_callback,
                        message,
                    ),
                    fail_on_latest_error=True,
                )
            except Exception as exc:
                item_note = (
                    f" (published layer item {published_item_id})"
                    if published_item_id
                    else ""
                )
                raise RuntimeError(
                    "The hosted tile layer published successfully"
                    f"{item_note}, but its cache job did not complete successfully: {exc}"
                ) from exc

            replacement_result = None
            archive_item_id = ""
            archive_deleted = False
            archive_delete_error = ""
            if options["operation_mode"] == "replace_existing":
                update_item_id = published_item_id
                target_item = gis.content.get(options["replace_target_id"])
                if target_item is None:
                    raise RuntimeError(
                        "The corrected update layer published successfully"
                        f" (published update layer item {update_item_id}), but the "
                        "selected production tile layer is no longer available."
                    )
                try:
                    wait_for_tile_cache_idle(
                        gis,
                        target_item,
                        status_callback=lambda message: self._set_arcgis_status(
                            status_callback,
                            message,
                        ),
                    )
                except Exception as exc:
                    raise RuntimeError(
                        "The corrected update layer published successfully"
                        f" (published update layer item {update_item_id}), but the "
                        f"production layer's cache work did not finish: {exc}"
                    ) from exc
                self._set_arcgis_status(
                    status_callback,
                    "Replacing the selected production tile layer and creating its archive...",
                )
                replacement_deadline = time.monotonic() + 300
                while True:
                    try:
                        replacement_result = replace_tile_layer(
                            gis,
                            options["replace_target_id"],
                            update_layer_item,
                            options["archive_service_name"],
                            replace_item_info=options["replace_item_info"],
                        )
                        break
                    except Exception as exc:
                        replacement_error = str(exc).casefold()
                        active_job_error = all(
                            phrase in replacement_error
                            for phrase in ("job", "active", "service")
                        )
                        if not active_job_error or time.monotonic() >= replacement_deadline:
                            update_note = (
                                f" (published update layer item {update_item_id})"
                                if update_item_id
                                else ""
                            )
                            raise RuntimeError(
                                "The corrected update layer published successfully"
                                f"{update_note}, but the production layer was not replaced: {exc}"
                            ) from exc
                        self._set_arcgis_status(
                            status_callback,
                            "ArcGIS Online still holds a cache-job lock; waiting before "
                            "retrying the same update layer...",
                        )
                        remaining_seconds = max(
                            1,
                            replacement_deadline - time.monotonic(),
                        )
                        try:
                            wait_for_tile_cache_idle(
                                gis,
                                update_layer_item,
                                timeout_seconds=remaining_seconds,
                            )
                            wait_for_tile_cache_idle(
                                gis,
                                target_item,
                                timeout_seconds=remaining_seconds,
                            )
                        except Exception as wait_exc:
                            raise RuntimeError(
                                "The corrected update layer published successfully"
                                f" (published update layer item {update_item_id}), but "
                                f"the service remained busy: {wait_exc}"
                            ) from wait_exc
                        time.sleep(min(5, remaining_seconds))
                tile_layer_item = gis.content.get(options["replace_target_id"])
                if tile_layer_item is None:
                    raise RuntimeError(
                        "ArcGIS Online confirmed the replacement, but the production item "
                        "could not be reloaded."
                    )
                archive_item_id = update_item_id
                sharing_result = None
            else:
                tile_layer_item = update_layer_item
                self._set_arcgis_status(status_callback, "Applying sharing settings...")
                try:
                    sharing_result = share_tile_layer(tile_layer_item, options)
                except Exception as exc:
                    tile_item_id = str(getattr(tile_layer_item, "id", "") or "")
                    item_note = f" (hosted layer item {tile_item_id})" if tile_item_id else ""
                    raise RuntimeError(
                        f"The hosted tile layer published successfully{item_note}, "
                        f"but sharing failed: {exc}"
                    ) from exc

            source_deleted = False
            source_delete_error = ""
            if options["operation_mode"] == "replace_existing":
                self._set_arcgis_status(
                    status_callback,
                    "Moving the temporary archive tile layer to the recycle bin...",
                )
                try:
                    archive_item = (
                        gis.content.get(archive_item_id)
                        if archive_item_id
                        else None
                    ) or update_layer_item
                    archive_deleted = bool(archive_item.delete())
                    if not archive_deleted:
                        archive_delete_error = (
                            "ArcGIS Online did not confirm deletion of the temporary "
                            "archive layer."
                        )
                except Exception as exc:
                    archive_delete_error = str(exc)

            delete_source_package = (
                options["operation_mode"] == "replace_existing"
                or options["delete_source_package"]
            )
            if delete_source_package:
                package_action = (
                    "Moving"
                    if options["operation_mode"] == "replace_existing"
                    else "Deleting"
                )
                package_destination = (
                    " to the recycle bin"
                    if options["operation_mode"] == "replace_existing"
                    else ""
                )
                self._set_arcgis_status(
                    status_callback,
                    f"{package_action} the uploaded source tile package"
                    f"{package_destination}...",
                )
                try:
                    source_deleted = bool(package_item.delete())
                    if not source_deleted:
                        source_delete_error = (
                            "ArcGIS Online did not confirm deletion of the uploaded "
                            "tile package."
                        )
                except Exception as exc:
                    source_delete_error = str(exc)

            return {
                "tile_layer_item": tile_layer_item,
                "package_item": package_item,
                "package_item_id": package_item_id,
                "source_deleted": source_deleted,
                "source_delete_error": source_delete_error,
                "sharing_result": sharing_result,
                "replacement_result": replacement_result,
                "archive_item_id": archive_item_id,
                "archive_deleted": archive_deleted,
                "archive_delete_error": archive_delete_error,
            }

    def publish_web_tile_layer(self):
        """Publish the current georeferenced image as an ArcGIS Online hosted tile layer."""
        controller = self.controller
        if not controller.current_image_path:
            messagebox.showerror("Publish Web Tile Layer", "Open an image before publishing.")
            return False
        if not self._has_valid_georeferencing_solution():
            messagebox.showerror(
                "Publish Web Tile Layer",
                "A valid georeferencing solution is required before publishing.",
            )
            return False
        if not self._has_projection_epsg():
            messagebox.showerror(
                "Publish Web Tile Layer",
                "Set the image projection (EPSG code) before publishing.",
            )
            return False

        try:
            arcpy_module = self._run_with_progress_dialog(
                "Publish Web Tile Layer",
                "Loading ArcGIS Pro geoprocessing tools...",
                lambda _status_callback: self._get_arcpy_module(),
            )
        except Exception as exc:
            controller.arcpy_import_error = exc
            arcpy_module = None
        if arcpy_module is None:
            messagebox.showerror(
                "Publish Web Tile Layer",
                self._format_arcpy_tile_error(getattr(controller, "arcpy_import_error", None)),
            )
            return False

        session = self._connect_arcgis(load_feature_layers=False)
        if not session:
            return False
        gis = session["gis"]

        try:
            folders, groups, tile_layers = self._run_with_progress_dialog(
                "Publish Web Tile Layer",
                "Loading ArcGIS Online folders, groups, and tile layers...",
                lambda status_callback: self._get_arcgis_publish_destinations(
                    gis,
                    status_callback=status_callback,
                ),
            )
        except Exception as exc:
            messagebox.showerror(
                "Publish Web Tile Layer",
                f"Unable to load ArcGIS Online publishing destinations:\n{exc}",
            )
            return False

        source_name = controller.current_image_display_name or os.path.basename(
            controller.current_image_path
        )
        base_name = os.path.splitext(source_name)[0] or "georeferenced_image"
        remembered_options = dict(getattr(controller, "tile_publish_options_memory", {}) or {})
        remembered_tags = remembered_options.get("tags")
        if isinstance(remembered_tags, (list, tuple)):
            remembered_options["tags"] = ", ".join(str(tag) for tag in remembered_tags)
        remembered_options.update(
            {
                "title": f"{base_name} Web Tiles",
                "service_name": normalize_service_name(f"{base_name}_web_tiles"),
                "snippet": f"Georeferenced web tile layer created from {source_name}.",
                "operation_mode": "publish_new",
                "replace_target_id": "",
                "archive_service_name": "",
                "replace_item_info": False,
            }
        )
        dialog_options = remembered_options
        while True:
            options = PublishWebTileLayerDialog.prompt(
                controller,
                folders,
                groups,
                tile_layers=tile_layers,
                initial_options=dialog_options,
            )
            if not options:
                return False
            controller.tile_publish_options_memory = dict(options)

            try:
                self._run_with_progress_dialog(
                    "Publish Web Tile Layer",
                    "Checking the target and service names before creating any items...",
                    lambda status_callback: self._preflight_web_tile_publish(
                        gis,
                        options,
                        status_callback=status_callback,
                    ),
                )
            except Exception as exc:
                if isinstance(exc, TileCacheBusyError):
                    heading = "The replacement target is currently busy."
                else:
                    heading = "The publishing request cannot proceed yet."
                return_to_dialog = messagebox.askyesno(
                    "Publish Web Tile Layer",
                    (
                        f"{heading}\n\n{exc}\n\n"
                        "No tile package or hosted layer was created by this attempt.\n\n"
                        "Return to the publishing dialog to adjust the request?"
                    ),
                )
                if return_to_dialog:
                    dialog_options = dict(options)
                    continue
                return False
            break

        try:
            publish_result = self._run_with_progress_dialog(
                "Publish Web Tile Layer",
                "Preparing the georeferenced image for tile caching...",
                lambda status_callback: self._publish_web_tile_worker(
                    gis,
                    arcpy_module,
                    options,
                    status_callback=status_callback,
                ),
            )
        except Exception as exc:
            messagebox.showerror("Publish Web Tile Layer", f"Publishing failed:\n{exc}")
            return False

        tile_layer_item = publish_result["tile_layer_item"]
        item_id = str(getattr(tile_layer_item, "id", "") or "")
        item_url = str(
            getattr(tile_layer_item, "homepage", "")
            or getattr(tile_layer_item, "url", "")
            or ""
        )
        replacing = options["operation_mode"] == "replace_existing"
        sharing_result = publish_result.get("sharing_result")
        sharing_warning = ""
        if isinstance(sharing_result, dict) and sharing_result.get("notSharedWith"):
            sharing_warning = (
                "\n\nThe layer published, but ArcGIS Online could not share it with: "
                + ", ".join(str(value) for value in sharing_result["notSharedWith"])
            )
        cleanup_note = ""
        cleanup_warning = False
        if replacing:
            cleanup_problems = []
            if not publish_result.get("archive_deleted"):
                archive_item_id = publish_result.get("archive_item_id") or "unknown"
                archive_problem = (
                    f"temporary archive layer {archive_item_id} was not deleted"
                )
                if publish_result.get("archive_delete_error"):
                    archive_problem += (
                        f": {publish_result['archive_delete_error']}"
                    )
                cleanup_problems.append(archive_problem)
            if not publish_result.get("source_deleted"):
                package_item_id = publish_result.get("package_item_id") or "unknown"
                package_problem = (
                    f"uploaded tile package {package_item_id} was not deleted"
                )
                if publish_result.get("source_delete_error"):
                    package_problem += (
                        f": {publish_result['source_delete_error']}"
                    )
                cleanup_problems.append(package_problem)
            if cleanup_problems:
                cleanup_warning = True
                cleanup_note = (
                    "\n\nThe replacement succeeded, but cleanup needs attention:\n- "
                    + "\n- ".join(cleanup_problems)
                )
            else:
                cleanup_note = (
                    "\n\nThe temporary archive layer and uploaded tile package "
                    "were moved to the recycle bin."
                )
        elif options["delete_source_package"]:
            if publish_result["source_deleted"]:
                cleanup_note = "\n\nThe uploaded source tile package was deleted as requested."
            else:
                cleanup_warning = True
                cleanup_note = (
                    "\n\nThe hosted layer published, but the source tile package "
                    "was not deleted."
                )
                if publish_result.get("source_delete_error"):
                    cleanup_note += f"\nDetails: {publish_result['source_delete_error']}"
        details = f"\n\nItem ID: {item_id}" if item_id else ""
        if item_url:
            details += f"\nItem page: {item_url}"
        success_text = (
            "The existing ArcGIS Online hosted web tile layer was replaced successfully."
            if replacing
            else "The ArcGIS Online hosted web tile layer published successfully."
        )
        show_result = messagebox.showwarning if cleanup_warning else messagebox.showinfo
        show_result(
            "Publish Web Tile Layer",
            success_text
            + details
            + cleanup_note
            + sharing_warning,
        )
        return True

    def save_as_tiff(self):
        controller = self.controller
        if not controller.current_image_path:
            messagebox.showerror("Error", "Open an image before saving.")
            return

        initial_name = None
        if controller.current_image_display_name:
            initial_name = os.path.splitext(controller.current_image_display_name)[0] + ".tif"

        filename = filedialog.asksaveasfilename(
            title="Save Image As",
            defaultextension=".tif",
            filetypes=[("TIFF", "*.tif *.tiff"), ("All Files", "*.*")],
            initialfile=initial_name,
        )
        if not filename:
            return

        has_georeferencing = self._has_valid_georeferencing_solution()
        has_projection = self._has_projection_epsg()
        options = TiffOptionsDialog.prompt(
            controller,
            has_georeferencing=has_georeferencing,
            has_projection=has_projection,
        )
        if not options:
            return

        save_kwargs = {"compression": options["compression"]}
        if options["compression"] == "jpeg" and options["quality"] is not None:
            save_kwargs["quality"] = options["quality"]
        if options["bigtiff"]:
            save_kwargs["bigtiff"] = True

        if options["geotiff_header"]:
            if not has_georeferencing:
                messagebox.showerror("Save Image", "A valid georeferencing solution is required to embed GeoTIFF metadata.")
                return
            if not has_projection:
                messagebox.showerror("Save Image", "Set an EPSG projection before embedding GeoTIFF metadata.")
                return
            try:
                save_kwargs["tiffinfo"] = self._build_geotiff_tiffinfo()
            except Exception as exc:
                messagebox.showerror("Save Image", f"Failed to prepare GeoTIFF metadata:\n{exc}")
                return

        try:
            with Image.open(controller.current_image_path) as img:
                save_image = img
                if options["compression"] == "jpeg" and img.mode not in ("RGB", "L"):
                    save_image = img.convert("RGB")
                save_image.save(filename, format="TIFF", **save_kwargs)
                if save_image is not img:
                    save_image.close()
        except Exception as exc:
            messagebox.showerror("Save Image", f"Failed to save TIFF:\n{exc}")
            return

        if options["write_worldfile"]:
            if not has_georeferencing:
                messagebox.showerror("Save Image", "A valid georeferencing solution is required to write a world file.")
                return
            worldfile_output_path = self._build_tiff_worldfile_output_path(filename)
            try:
                write_worldfile(
                    controller.affine_matrix,
                    controller.translation_vector,
                    output_path=worldfile_output_path,
                    extension="tfw",
                )
            except Exception as exc:
                messagebox.showerror("Save Image", f"TIFF saved, but world file export failed:\n{exc}")
                return

        success_message = "TIFF image saved successfully."
        if options["geotiff_header"] and options["write_worldfile"]:
            success_message = "TIFF image saved with GeoTIFF metadata and a world file."
        elif options["geotiff_header"]:
            success_message = "TIFF image saved with GeoTIFF metadata."
        elif options["write_worldfile"]:
            success_message = "TIFF image saved with a world file."
        messagebox.showinfo("Save Image", success_message)
