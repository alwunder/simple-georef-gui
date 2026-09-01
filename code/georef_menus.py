"""Menu and toolbar builders for the Simple Georef GUI."""

import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk

from .georef_resources import asset_path


class ToolTip:
    """Simple tooltip widget modeled after the provided example from
    https://stackoverflow.com/questions/20399243/display-message-when-hovering-over-something-with-mouse-cursor-in-python."""

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tooltip_window = None
        widget.bind('<Enter>', self._on_enter)
        widget.bind('<Leave>', self._on_leave)

    def _on_enter(self, event):
        self.show_tooltip(event)

    def _on_leave(self, _event):
        self.hide_tooltip()

    def show_tooltip(self, event=None):
        if self.tooltip_window is not None:
            return
        self.tooltip_window = tip_window = tk.Toplevel(self.widget)
        tip_window.wm_overrideredirect(1)
        if event is not None:
            x_position = event.x_root + 10
            y_position = event.y_root + 10
        else:
            x_position = self.widget.winfo_rootx() + 10
            y_position = self.widget.winfo_rooty() + 10
        tip_window.wm_geometry("+{}+{}".format(x_position, y_position))
        label = tk.Label(
            tip_window,
            text=self.text,
            background="#ffffe0",
            relief='solid',
            borderwidth=1,
        )
        label.pack()

    def hide_tooltip(self):
        tip_window = self.tooltip_window
        if tip_window is None:
            return
        tip_window.destroy()
        self.tooltip_window = None


def create_menubar(root, callbacks):
    """Build the main menubar using callbacks provided by the controller."""
    menubar = tk.Menu(root)

    file_menu = tk.Menu(menubar, tearoff=0)
    file_menu.add_command(label="Open Image...", command=callbacks["open_file"], accelerator="Ctrl+O")
    file_menu.add_command(label="Save As TIFF Image...", command=callbacks["save_as_tiff"], accelerator="Ctrl+Shift+S")
    file_menu.add_separator()
    file_menu.add_command(label="Export World File...", command=callbacks["export_world_file"])
    file_menu.add_command(label="Export Vector Features...", command=callbacks["export_vector_features"])
    file_menu.add_command(
        label="Publish Web Tile Layer to ArcGIS Online...",
        command=callbacks["publish_web_tile_layer"],
    )
    file_menu.add_separator()
    file_menu.add_command(label="ArcGIS Online Sign Out", command=callbacks["sign_out_arcgis"])
    file_menu.add_separator()
    file_menu.add_command(label="Exit", command=callbacks["exit"], accelerator="Alt+F4")
    menubar.add_cascade(label="File", menu=file_menu)

    view_menu = tk.Menu(menubar, tearoff=0)
    view_menu.add_command(label="Zoom to Full Extent", command=callbacks["zoom_full_extent"], accelerator="Ctrl+0")
    view_menu.add_command(label="Zoom 1:1 Resolution", command=callbacks["zoom_1_1"], accelerator="Shift+Ctrl+0")
    view_menu.add_command(label="Zoom In", command=callbacks["zoom_in"], accelerator="+")
    view_menu.add_command(label="Zoom Out", command=callbacks["zoom_out"], accelerator="-")
    menubar.add_cascade(label="View", menu=view_menu)

    georef_menu = tk.Menu(menubar, tearoff=0)
    georef_menu.add_command(label="Set Projection", command=callbacks["set_projection"])
    georef_menu.add_command(label="Toggle GCP Table", command=callbacks["toggle_gcp_table"])
    georef_menu.add_separator()
    georef_menu.add_command(label="Measure Image Scale", command=callbacks["set_scale"])
    georef_menu.add_command(
        label="Add Single GCP / Azimuth", command=callbacks["define_ground_control_azimuth"]
    )
    georef_menu.add_command(label="Add Ground Control Point", command=callbacks["define_ground_control_point"])
    georef_menu.add_separator()
    georef_menu.add_command(label="Draw Irregular Area of Interest", command=callbacks["draw_area_of_interest"])
    georef_menu.add_command(
        label="Draw Rectangular Area of Interest",
        command=callbacks["draw_area_of_interest_rectangular"],
    )
    georef_menu.add_command(
        label="Draw Orthogonal Area of Interest",
        command=callbacks["draw_area_of_interest_orthogonal"],
    )
    georef_menu.add_command(
        label="Area of Interest from Image Extent",
        command=callbacks["draw_area_of_interest_from_extent"],
    )
    georef_menu.add_separator()
    georef_menu.add_command(label="Load Georeferencing Info...", command=callbacks["load_georef_info"])
    georef_menu.add_command(label="Save Georeferencing Info...", command=callbacks["save_georef_info"])
    menubar.add_cascade(label="Georeference", menu=georef_menu)

    attributes_menu = tk.Menu(menubar, tearoff=0)
    attributes_menu.add_command(
        label="Load File Name Schema...",
        command=callbacks["load_file_name_schema"],
    )
    attributes_menu.add_command(
        label="Clear File Name Schema",
        command=callbacks["clear_file_name_schema"],
        state="disabled",
    )
    attributes_menu.add_command(
        label="Set Output File Name Templates...",
        command=callbacks["configure_output_file_names"],
        state="disabled",
    )
    menubar.add_cascade(label="Attributes", menu=attributes_menu)

    root.config(menu=menubar)
    # Expose commonly used menus so callers can append additional actions.
    menubar.file_menu = file_menu
    menubar.view_menu = view_menu
    menubar.georef_menu = georef_menu
    menubar.attributes_menu = attributes_menu
    return menubar


def create_toolbar(parent, callbacks, button_style="Toolbar.TButton"):
    """Create a toolbar frame populated with menu actions."""
    toolbar = ttk.Frame(parent)
    buttons = {}

    button_specs = [
        (
            "Open Image",
            callbacks["open_file"],
            asset_path("FolderOpen_e838.png"),
            "Open an image or PDF to start georeferencing",
        ),
        (
            "Save Image As",
            callbacks["save_as_tiff"],
            asset_path("SaveCopy_ea35.png"),
            "Save as TIFF image...",
        ),
        (
            "Separator",
            "",
            "",
            "",
        ),
        (
            "Full Extent",
            callbacks["zoom_full_extent"],
            asset_path("FitPage_e9a6.png"),
            "Zoom to show the entire image",
        ),
        (
            "Zoom 1:1",
            callbacks["zoom_1_1"],
            asset_path("Zoom1-1_e71e.png"),
            "Zoom 1:1 (screen:image) based on current view center",
        ),
        (
            "Zoom +",
            callbacks["zoom_in"],
            asset_path("ZoomIn_e8a3.png"),
            "Zoom in",
        ),
        (
            "Zoom -",
            callbacks["zoom_out"],
            asset_path("ZoomOut_e71f.png"),
            "Zoom out",
        ),
        (
            "Separator",
            "",
            "",
            "",
        ),
        (
            "Identify",
            callbacks["select_identify_tool"],
            asset_path("Click_e8b0.png"),
            "Report pixel/map coordinates by clicking the image",
        ),
        (
            "Set CRS",
            callbacks["set_projection"],
            asset_path("TiltUp_e809.png"),
            "Specify the EPSG coordinate reference system",
        ),
        (
            "Toggle GCP Table",
            callbacks["toggle_gcp_table"],
            asset_path("AllApps_e71d.png"),
            "Show or hide the ground control point table",
        ),
        (
            "Separator",
            "",
            "",
            "",
        ),
        (
            "Measure Image Scale",
            callbacks["set_scale"],
            asset_path("UnitHoriz_ecc6.png"),
            "Measure a scale bar on the map image (synthetic affine)",
        ),
        (
            "Single GCP-Azimuth",
            callbacks["define_ground_control_azimuth"],
            asset_path("GCPAzimuth_eb3c.png"),
            "Add a ground control point and azimuth line (synthetic affine)",
        ),
        (
            "Add Ground Control Point",
            callbacks["define_ground_control_point"],
            asset_path("GCPCoords_eb1d.png"),
            "Add a ground control point and define map coordinates (standard affine)",
        ),
        (
            "Separator",
            "",
            "",
            "",
        ),
        (
            "Draw AOI - Irregular",
            callbacks["draw_area_of_interest"],
            asset_path("DrawAOIRegular.png"),
            "Define an area of interest with multiple points (requires 3 GCPs)",
        ),
        (
            "Draw AOI - Rectangle",
            callbacks["draw_area_of_interest_rectangular"],
            asset_path("DrawAOIRectangular.png"),
            "Define an area of interest with a rectangle using two corner clicks",
        ),
        (
            "Draw AOI - Orthogonal",
            callbacks["draw_area_of_interest_orthogonal"],
            asset_path("DrawAOIOrthogonal.png"),
            "Define an area of interest with orthogonal segments; hold Ctrl to draw a free-angle segment",
        ),
        (
            "Separator",
            "",
            "",
            "",
        ),
        (
            "Load Georef Info",
            callbacks["load_georef_info"],
            asset_path("GeorefInfoImport_eb1d.png"),
            "Load georeferencing information from JSON",
        ),
        (
            "Save Georef Info",
            callbacks["save_georef_info"],
            asset_path("GeorefInfoExport_eb1d.png"),
            "Save georeferencing information to JSON",
        ),
        (
            "Separator",
            "",
            "",
            "",
        ),
        (
            "Export World File",
            callbacks["export_world_file"],
            asset_path("WorldWrite_e909.png"),
            "Export a world file for the current image",
        ),
        (
            "Export Vector Features",
            callbacks["export_vector_features"],
            asset_path("ExportAOI_e91b.png"),
            "Export vector AOI features from the georeferenced image",
        ),
    ]

    for idx, (text, command, image, tooltip_text) in enumerate(button_specs):
        if text == "Separator":
            btn = ttk.Separator(toolbar, orient="vertical")
            btn.grid(row=0, column=idx, padx=2, sticky="ns")
            continue
        if text == "Open Image":
            button_image = Image.open(image).resize((32, 32))
            button_photo = ImageTk.PhotoImage(button_image)
            btn = ttk.Button(toolbar, text="", command=command, image=button_photo, padding=0, style=button_style)
            btn.image = button_photo
            btn.grid(row=0, column=idx, padx=(4,0), pady=0)
            buttons[text] = btn
            ToolTip(btn, tooltip_text)
            continue
        button_image = Image.open(image).resize((32, 32))
        button_photo = ImageTk.PhotoImage(button_image)
        btn = ttk.Button(toolbar, text="", command=command, image=button_photo, padding=0, style=button_style)
        btn.image = button_photo
        btn.grid(row=0, column=idx, padx=0, pady=0)
        buttons[text] = btn
        ToolTip(btn, tooltip_text)

    return toolbar, buttons
