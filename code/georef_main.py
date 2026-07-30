"""Main application functions for the Simple Georef GUI"""

import math
import multiprocessing as mp
import os
import tkinter as tk
from tkinter import scrolledtext, ttk

import numpy as np
from PIL import Image, ImageTk

from . import georef_actions, georef_menus
from .georef_crs_trans import (
    Inputs,
    apply_affine,
    calculate_gcp_pixel_residuals,
    solve_affine_from_inputs,
)
from .georef_gcptable import GcpTablePanel

# ---------------------------
# Progress dialog helper
# ---------------------------
class ProgressDialog(tk.Toplevel):
    """Simple reusable progress dialog with an indeterminate bar."""

    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent
        self.withdraw()
        self.transient(parent)
        self.resizable(False, False)
        self.title("Working...")
        self.protocol("WM_DELETE_WINDOW", lambda: None)

        self.dialog_width = 350
        self.dialog_height = 120
        self.progress_message = tk.StringVar(value="Task message")
        self._progress_running = False

        container = ttk.Frame(self, padding=(12, 12, 12, 12))
        container.pack(fill="both", expand=True)

        progressbar_container = ttk.Frame(container)
        progressbar_container.pack(side="bottom", fill="x")

        self.message_label = ttk.Label(
            container,
            textvariable=self.progress_message,
            wraplength=self.dialog_width - 32,
            justify="left",
            anchor="nw",
        )
        self.message_label.pack(fill="both", expand=True, pady=(0, 8))

        self.progressbar = ttk.Progressbar(
            progressbar_container,
            mode="indeterminate",
            orient="horizontal",
            length=self.dialog_width - 32,
        )
        self.progressbar.pack(fill="x")
        self.geometry(f"{self.dialog_width}x{self.dialog_height}")
        self.minsize(self.dialog_width, self.dialog_height)
        self.maxsize(self.dialog_width, self.dialog_height)

    def show(self, title_text="Working...", message_text="Task message"):
        """Display the dialog with the provided title/label."""

        is_visible = bool(self.winfo_viewable())
        self.title(title_text)
        self.update_message(message_text)
        if not self._progress_running:
            self.progressbar.start(10)
            self._progress_running = True
        if not is_visible:
            self._center_over_parent()
            self.deiconify()
            self.lift(self.parent)

    def update_message(self, message_text):
        self.progress_message.set(message_text)
        self.update_idletasks()

    def hide(self):
        """Hide the dialog and stop the animation."""

        if self._progress_running:
            self.progressbar.stop()
            self._progress_running = False
        self.withdraw()

    def _center_over_parent(self):
        if not self.parent.winfo_exists():
            return
        self.update_idletasks()
        parent_x = self.parent.winfo_rootx()
        parent_y = self.parent.winfo_rooty()
        parent_w = self.parent.winfo_width()
        parent_h = self.parent.winfo_height()
        x = parent_x + max(0, (parent_w - self.dialog_width) // 2)
        y = parent_y + max(0, (parent_h - self.dialog_height) // 2)
        self.geometry(f"{self.dialog_width}x{self.dialog_height}+{x}+{y}")

# ---------------------------
# Main Application
# ---------------------------
class GeoRefApp(tk.Tk):
    """Main Tk application window and shared georeferencing state."""

    def __init__(self):
        super().__init__()
        self.base_title = "SimpleGeorefGUI"
        self.current_image_display_name = None
        self.update_window_title()
        self.iconbitmap(default="code/assets/Globe2_f49a.ico")
        self.geometry("1280x896")
        self.option_add('*tearOff', False)

        # App state
        self.current_image_path = None
        self.zoom_widget = None
        self.ref_points = []      # (pixel_x, pixel_y, map_x, map_y)
        self.area_of_interest_points = []
        self.area_of_interest_map_coords = []
        self.area_of_interest_preview_item = None
        self.area_of_interest_shape_item = None
        self.affine_matrix = None
        self.translation_vector = None
        self.azimuth_reference = None
        self.azimuth_line_points = []
        self.azimuth_preview_item = None
        self.azimuth_type = None
        self.azimuth_inputs = None
        self.scale_line_points = []
        self.scale_preview_item = None
        self.gcp_source_marker_photo = None
        self.gcp_target_marker_photo = None
        self.gcp_source_marker_items = []
        self.gcp_target_marker_items = []
        self.i_sb0 = None
        self.j_sb0 = None
        self.i_sb1 = None
        self.j_sb1 = None
        self.Dm_scale = None
        self.scale_value = None
        self.map_units_per_pixel = None
        self.georef_solution_method = None
        self.synthetic_control_points = None
        self.georef_mode = "standard"
        self.projection_value = None
        self.projection_epsg = None
        self.projection_units = None
        self.gcp_input_epsg_memory = None
        self.carter_input_memory = None
        self.export_options_memory = {
            "format": "GeoJSON",
            "include_custom_aoi": True,
            "include_image_extent": True,
            "operation_mode": "append",
            "replace_target_field": None,
            "replace_source_field": None,
        }
        self.file_name_schema = None
        self.file_name_schema_path = None
        self.output_name_overrides = {
            "georef_json": "",
            "feature_export": "",
            "world_file": "",
        }
        self._temp_pdf_image = None
        self.arcgis_session = None
        self.arcgis_layer_cache = None
        self.arcgis_layer_filter = ""
        self.tile_publish_options_memory = {}

        # UI references
        self.thumbnail_photo = None
        self.thumbnail_canvas_image_id = None
        self.thumbnail_placeholder_text_id = None
        self.thumbnail_viewport_rect = None
        self.thumbnail_scale_factors = (1.0, 1.0)
        self.thumbnail_offset = (0.0, 0.0)
        self.thumbnail_original_size = (1, 1)
        self.status_label = None
        self.map_info_label = None
        self.agol_status_label = None
        self.message_label = None
        self.georef_info_label = None
        self.toolbar = None
        self.toolbar_buttons = {}
        self.active_tool_button = None
        self.center_crosshair_var = tk.BooleanVar(value=False)
        #self.ref_count_text = tk.StringVar(value="Ref Points: 0")
        #self.aoi_count_text = tk.StringVar(value="AOI Points: 0")
        self.georef_info_text = tk.StringVar(value="Open an image to begin georeferencing.")
        self.aoi_visibility_var = tk.BooleanVar(value=True)
        # Crosshair leg length in display pixels; adjust to taste when experimenting.
        self.center_crosshair_leg_length = 80
        self.georef_inputs = Inputs()
        self.gcp_table_panel = None
        self.gcp_table_frame = None
        self.gcp_show_map_units_var = tk.BooleanVar(value=False)

        self.actions = georef_actions.GeoRefActions(self)

        # click mode: "identify" / "ground_control_point" / "area_of_interest"
        self._click_mode = "identify"
        self._canvas_cursor = "arrow"
        self._pointer_inside_canvas = False
        self._canvas_cursor_events_bound = False

        # UI
        self.create_menus()
        self.create_widgets()

        # Shared dialogs
        self.progress_dialog = ProgressDialog(self)

        s = ttk.Style()
        #print(s.theme_names())  # Prints list of available themes
        # Choices are 'clam', 'alt', 'default', 'classic', 'vista', 'xpnative' (vista is default)
        #s.theme_use("alt")
        print(f"Current ttk.Style() theme: {s.theme_use()}")

    def _append_marker_debug_log(self, message_text):
        try:
            print(message_text)
        except Exception:
            pass

    def _load_marker_image(self, image_path, marker_name):
        with Image.open(image_path) as marker_image:
            source_mode = marker_image.mode
            rgba_marker = marker_image.convert("RGBA")
            rgba_array = np.array(rgba_marker, dtype=np.float32)

        rgb_array = rgba_array[:, :, :3]
        alpha_array = rgba_array[:, :, 3]
        black_mask = (
            (rgb_array[:, :, 0] == 0)
            & (rgb_array[:, :, 1] == 0)
            & (rgb_array[:, :, 2] == 0)
        )
        if np.any(black_mask):
            alpha_baseline = float(np.median(alpha_array[black_mask]))
        else:
            alpha_baseline = float(np.percentile(alpha_array, 5))

        alpha_normalized = (alpha_array - alpha_baseline) * (255.0 / max(1.0, (255.0 - alpha_baseline)))
        alpha_normalized = np.clip(alpha_normalized, 0.0, 255.0)
        rgba_array[:, :, 3] = alpha_normalized

        normalized_rgba = Image.fromarray(rgba_array.astype(np.uint8), "RGBA")
        normalized_alpha_range = normalized_rgba.getchannel("A").getextrema()
        self._append_marker_debug_log(
            f"Marker image loaded: {marker_name}, mode={source_mode}, baseline={alpha_baseline:.2f}, "
            f"alpha_range={normalized_alpha_range}, path={image_path}"
        )
        return ImageTk.PhotoImage(normalized_rgba)

    def ensure_gcp_marker_images(self):
        if self.gcp_source_marker_photo is None:
            source_path = os.path.join("code", "assets", "GeorefSource.png")
            self.gcp_source_marker_photo = self._load_marker_image(source_path, "GeorefSource.png")
        if self.gcp_target_marker_photo is None:
            target_path = os.path.join("code", "assets", "GeorefTarget.png")
            self.gcp_target_marker_photo = self._load_marker_image(target_path, "GeorefTarget.png")

    def predict_pixel_coordinates(self, map_x, map_y):
        if self.affine_matrix is None or self.translation_vector is None:
            return None
        try:
            inverse_affine = np.linalg.inv(self.affine_matrix)
            map_vector = np.array([float(map_x), float(map_y)]) - self.translation_vector
            pixel_vector = inverse_affine @ map_vector
            return float(pixel_vector[0]), float(pixel_vector[1])
        except Exception:
            return None


    def update_window_title(self):
        if self.current_image_display_name:
            self.title(f"{self.base_title} - {self.current_image_display_name}")
        else:
            self.title(self.base_title)

    def create_menus(self):
        self.menubar = georef_menus.create_menubar(self, self.actions.callbacks)
        self.actions._set_file_name_schema_menu_state()
        if hasattr(self.menubar, "view_menu"):
            self.menubar.view_menu.add_separator()
            self.menubar.view_menu.add_checkbutton(
                label="Show Canvas Center Crosshair",
                variable=self.center_crosshair_var,
                command=self.actions.toggle_center_crosshair,
                accelerator="Ctrl+H",
            )

    def create_widgets(self):
        # Main frame to host the ZoomPanCanvas and toolbar
        self.main_frame = ttk.Frame(self)
        self.main_frame.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.main_frame.columnconfigure(0, weight=1)
        self.main_frame.rowconfigure(0, weight=0)
        self.main_frame.rowconfigure(1, weight=1)
        self.main_frame.rowconfigure(5, weight=0)
        self.main_frame.rowconfigure(2, weight=0)

        self.toolbar_style = ttk.Style(self)
        self.toolbar_style.configure("Toolbar.TButton", padding=0)
        self.toolbar_style.configure(
            "ToolbarActive.TButton",
            padding=0,
            relief="sunken",
            background="#dbe9ff",
        )
        self.toolbar_style.map(
            "ToolbarActive.TButton",
            background=[("active", "#dbe9ff"), ("!disabled", "#dbe9ff")],
            relief=[("active", "sunken"), ("!disabled", "sunken")],
        )

        self.toolbar, self.toolbar_buttons = georef_menus.create_toolbar(
            self.main_frame, self.actions.callbacks, button_style="Toolbar.TButton"
        )
        self.toolbar.grid(row=0, column=0, sticky="ew", pady=(2, 4))
        self.set_active_tool_button("Identify")

        self.gcp_table_frame = ttk.Frame(self.main_frame)
        self.gcp_table_frame.grid(row=2, column=0, sticky="ew", padx=2, pady=(2, 0))
        self.gcp_table_frame.columnconfigure(0, weight=1)
        self.gcp_table_panel = GcpTablePanel(
            self.gcp_table_frame,
            on_row_toggle=self._on_gcp_rows_changed,
        )
        self.gcp_table_panel.grid(row=0, column=0, sticky="ew")
        self.gcp_units_checkbox = ttk.Checkbutton(
            self.gcp_table_frame,
            text="Show residuals in map units",
            variable=self.gcp_show_map_units_var,
            command=self._on_toggle_gcp_units,
        )
        self.gcp_units_checkbox.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.gcp_method_label = ttk.Label(self.gcp_table_frame, text="Method: —", anchor="e")
        self.gcp_method_label.grid(row=1, column=0, sticky="e", padx=(12, 0))
        self.gcp_table_frame.columnconfigure(1, weight=0)
        self._update_gcp_method_label(self.georef_solution_method)
        self.hide_gcp_table()


        # Status bar across the bottom
        self.status_frame = ttk.Frame(self, padding=2)
        self.status_frame.grid(row=5, column=0, columnspan=2, sticky="ew")
        self.status_frame.columnconfigure(0, weight=1)
        self.status_frame.columnconfigure(1, weight=0)
        self.status_frame.columnconfigure(2, weight=0)

        self.status_separator = ttk.Separator(self.status_frame, orient="horizontal")
        self.status_separator.grid(row=0, column=0, sticky="ew", columnspan=3)

        self.status_label = ttk.Label(
            self.status_frame, text="Open an image to begin georeferencing", anchor="w", font=("TkDefaultFont", 9)
        )
        self.status_label.grid(row=1, column=0, sticky="w")

        self.map_info_label = ttk.Label(self.status_frame, text="", anchor="e", font=("TkDefaultFont", 9))
        self.map_info_label.grid(row=1, column=1, sticky="e", padx=(10, 0))

        self.agol_status_label = ttk.Label(self.status_frame, text="", anchor="e", font=("TkDefaultFont", 9))
        self.agol_status_label.grid(row=1, column=2, sticky="e", padx=(14, 0))
        self.update_arcgis_status_label()

        # Thumbnail on the right
        self.thumbnail_frame = ttk.Frame(self, width=260)
        self.thumbnail_frame.grid(row=0, column=1, sticky="ns")
        self.thumbnail_canvas = tk.Canvas(self.thumbnail_frame, width=240, height=240, bg="black")
        self.thumbnail_canvas.grid(row=0, sticky="new", padx=5, pady=5)
        self.thumbnail_canvas_image_id = None
        self.thumbnail_placeholder_text_id = self.thumbnail_canvas.create_text(
            120, 120, text="Thumbnail will appear here", fill="white"
        )
        self.thumbnail_viewport_rect = self.thumbnail_canvas.create_rectangle(
            0, 0, 0, 0, outline="red", width=2
        )

        # Reference information below the thumbnail
        #self.ref_count_label = ttk.Label(
            #self.thumbnail_frame, textvariable=self.ref_count_text, anchor="w", font=("TkDefaultFont", 9)
        #)
        #self.ref_count_label.grid(row=2, padx=5, pady=(0, 0), sticky="w")
        #self.aoi_count_label = ttk.Label(
            #self.thumbnail_frame, textvariable=self.aoi_count_text, anchor="w", font=("TkDefaultFont", 9)
        #)
        #self.aoi_count_label.grid(row=3, padx=5, pady=(0, 5), sticky="w")
        #   Add additional image information here (Color mode, DPI, etc.)

        # Application messages for tools below the thumbnail frame
        self.info_frame = ttk.LabelFrame(self.thumbnail_frame, text="Messages:")
        self.info_frame.grid(row=5, padx=5, pady=2, sticky="sew")

        self.message_label = ttk.Label(
            self.info_frame,
            text="",
            anchor="w",
            justify="left",
            width=32,
            wraplength=230,
            font=("Consolas", 9),
        )
        self.message_label.grid(row=6, padx=5, pady=(2, 4), sticky="w")

        # Georeferencing info
        self.georef_info_frame = ttk.LabelFrame(self.thumbnail_frame, text="Georeferencing:")
        self.georef_info_frame.grid(row=6, padx=5, pady=2, sticky="sew")

        self.georef_info_label = ttk.Label(
            self.georef_info_frame,
            textvariable=self.georef_info_text,
            anchor="w",
            justify="left",
            width=32,
            wraplength=230,
            font=("Consolas", 9),
        )
        self.georef_info_label.grid(row=0, padx=5, pady=(2, 4), sticky="w")

        # Area of Interest info
        self.aoi_info_frame = ttk.LabelFrame(self.thumbnail_frame, text="Area of Interest:")
        self.aoi_info_frame.grid(row=7, padx=5, pady=2, sticky="nsew")

        self.aoi_visibility_check = ttk.Checkbutton(
            self.aoi_info_frame,
            text="Show AOI",
            variable=self.aoi_visibility_var,
            command=self.toggle_area_of_interest_visibility,
        )
        self.aoi_visibility_check.grid(row=0, padx=5, pady=(0, 4), sticky="w")

        self.aoi_info_textbox = scrolledtext.ScrolledText(
            self.aoi_info_frame,
            width=32,
            wrap=tk.WORD,
            font=("Consolas", 8),
            state=tk.DISABLED,
            relief="flat",
            background="systemMenu",
        )
        self.aoi_info_textbox.grid(row=1, padx=5, pady=(2, 4), sticky="nsew")
        self.aoi_info_frame.rowconfigure(1, weight=1)
        self.aoi_info_frame.columnconfigure(0, weight=1)


    def set_active_tool_button(self, button_key=None):
        """Visually indicate which toolbar tool is active."""
        self.active_tool_button = button_key
        if not getattr(self, "toolbar_buttons", None):
            return
        for name, button in self.toolbar_buttons.items():
            try:
                if name == button_key:
                    button.configure(style="ToolbarActive.TButton")
                    button.state(["pressed"])
                else:
                    button.configure(style="Toolbar.TButton")
                    button.state(["!pressed"])
            except tk.TclError as e:
                print(f"Failed to set active style for {name}: {e.args[0]}")
                button.configure(style="Toolbar.TButton")

    def set_canvas_cursor(self, cursor_name="arrow"):
        """Update the cursor used when the pointer is over the canvas."""
        self._canvas_cursor = cursor_name or "arrow"
        self._apply_canvas_cursor()

    def _attach_canvas_cursor_events(self):
        if getattr(self, "_canvas_cursor_events_bound", False):
            return
        zoom_widget = getattr(self, "zoom_widget", None)
        if not zoom_widget:
            return
        canvas = zoom_widget.canvas
        canvas.bind("<Enter>", self._on_canvas_enter, add="+")
        canvas.bind("<Leave>", self._on_canvas_leave, add="+")
        self._canvas_cursor_events_bound = True
        self._apply_canvas_cursor()

    def _on_canvas_enter(self, _event=None):
        self._pointer_inside_canvas = True
        self._apply_canvas_cursor()

    def _on_canvas_leave(self, _event=None):
        self._pointer_inside_canvas = False
        self._apply_canvas_cursor()

    def _apply_canvas_cursor(self):
        cursor_to_use = self._canvas_cursor if self._pointer_inside_canvas else "arrow"
        self.config(cursor=cursor_to_use)

    def set_instruction_text(self, message_text):
        self.set_message_text(message_text)

    def set_message_text(self, message_text):
        if getattr(self, "message_label", None):
            self.message_label.config(text=message_text)

    def show_progress(self, title_text="Working...", message_text="Please wait"):
        if getattr(self, "progress_dialog", None):
            self.progress_dialog.show(title_text,message_text)

    def hide_progress(self):
        if getattr(self, "progress_dialog", None):
            self.progress_dialog.hide()

    # -------------------------
    # File / Image functions
    # -------------------------
    def generate_thumbnail(self, image_path_or_pil):
        try:
            if isinstance(image_path_or_pil, str):
                img = Image.open(image_path_or_pil)
            else:
                img = image_path_or_pil
            orig_w, orig_h = img.size
            if orig_w == 0 or orig_h == 0:
                raise ValueError("Image has invalid dimensions")
            canvas_w = self.thumbnail_canvas.winfo_width()
            canvas_h = self.thumbnail_canvas.winfo_height()
            if canvas_w <= 1:
                canvas_w = int(float(self.thumbnail_canvas.cget("width")))
            if canvas_h <= 1:
                canvas_h = int(float(self.thumbnail_canvas.cget("height")))
            scale_x = min(1.0, canvas_w / float(orig_w))
            scale_y = min(1.0, canvas_h / float(orig_h))
            scale = min(scale_x, scale_y)
            thumb_w = max(1, int(round(orig_w * scale)))
            thumb_h = max(1, int(round(orig_h * scale)))
            thumb = img.resize((thumb_w, thumb_h), Image.LANCZOS)
            self.thumbnail_photo = ImageTk.PhotoImage(thumb)

            if self.thumbnail_canvas_image_id:
                self.thumbnail_canvas.delete(self.thumbnail_canvas_image_id)
            if self.thumbnail_placeholder_text_id:
                self.thumbnail_canvas.delete(self.thumbnail_placeholder_text_id)
                self.thumbnail_placeholder_text_id = None

            self.thumbnail_canvas_image_id = self.thumbnail_canvas.create_image(
                canvas_w / 2,
                canvas_h / 2,
                anchor="center",
                image=self.thumbnail_photo,
            )
            actual_scale_x = thumb_w / float(orig_w)
            actual_scale_y = thumb_h / float(orig_h)
            self.thumbnail_scale_factors = (actual_scale_x, actual_scale_y)
            offset_x = (canvas_w - thumb_w) / 2.0
            offset_y = (canvas_h - thumb_h) / 2.0
            self.thumbnail_offset = (offset_x, offset_y)
            self.thumbnail_original_size = (orig_w, orig_h)
            self.thumbnail_canvas.tag_raise(self.thumbnail_viewport_rect)
            self.update_thumbnail_viewport()
        except Exception as exc:
            if self.thumbnail_canvas_image_id:
                self.thumbnail_canvas.delete(self.thumbnail_canvas_image_id)
                self.thumbnail_canvas_image_id = None
            if not self.thumbnail_placeholder_text_id:
                self.thumbnail_placeholder_text_id = self.thumbnail_canvas.create_text(
                    120, 120, text="Thumbnail failed", fill="white"
                )
            self.thumbnail_canvas.itemconfig(
                self.thumbnail_placeholder_text_id,
                text=f"Thumbnail failed:\n{exc}"
            )
        finally:
            if isinstance(image_path_or_pil, str) and 'img' in locals():
                try:
                    img.close()
                except Exception:
                    pass

    def update_thumbnail_viewport(self):
        if not getattr(self, "thumbnail_canvas", None):
            return
        if not self.zoom_widget or not hasattr(self.zoom_widget, "get_viewport_image_bounds"):
            self.thumbnail_canvas.coords(self.thumbnail_viewport_rect, 0, 0, 0, 0)
            return
        if self.thumbnail_canvas_image_id is None:
            return
        viewport = self.zoom_widget.get_viewport_image_bounds()
        if not viewport:
            self.thumbnail_canvas.coords(self.thumbnail_viewport_rect, 0, 0, 0, 0)
            return

        offset_x, offset_y = self.thumbnail_offset
        scale_x, scale_y = self.thumbnail_scale_factors
        if scale_x <= 0 or scale_y <= 0:
            return
        canvas_w = self.thumbnail_canvas.winfo_width()
        canvas_h = self.thumbnail_canvas.winfo_height()
        if canvas_w <= 1:
            canvas_w = int(float(self.thumbnail_canvas.cget("width")))
        if canvas_h <= 1:
            canvas_h = int(float(self.thumbnail_canvas.cget("height")))

        x0 = offset_x + viewport[0] * scale_x
        y0 = offset_y + viewport[1] * scale_y
        x1 = offset_x + viewport[2] * scale_x
        y1 = offset_y + viewport[3] * scale_y

        x0 = max(0, min(canvas_w, x0))
        y0 = max(0, min(canvas_h, y0))
        x1 = max(0, min(canvas_w, x1))
        y1 = max(0, min(canvas_h, y1))

        self.thumbnail_canvas.coords(self.thumbnail_viewport_rect, x0, y0, x1, y1)
        self.thumbnail_canvas.tag_raise(self.thumbnail_viewport_rect)

    # -------------------------
    # View + info helpers
    # -------------------------
    def update_arcgis_status_label(self):
        if not getattr(self, "agol_status_label", None):
            return
        session = getattr(self, "arcgis_session", None)
        username = ""
        if isinstance(session, dict):
            username = str(session.get("username", "")).strip()
        if username:
            self.agol_status_label.config(text=f"AGOL: Signed in as {username}")
        else:
            self.agol_status_label.config(text="AGOL: Not signed in")

    def update_info_label(self):
        if getattr(self, "map_info_label", None):
            info_parts = []
            if getattr(self, "projection_value", None) is not None:
                epsg_text = f"EPSG:{self.projection_epsg} " if getattr(self, "projection_epsg", None) else ""
                info_parts.append(f"Projection: {epsg_text}{self.projection_value} ({self.projection_units})")
            self.map_info_label.config(text="  ".join(info_parts))

        #if getattr(self, "ref_count_text", None):
            #self.ref_count_text.set(f"Ref Points: {len(self.ref_points)}")
        self.update_arcgis_status_label()

        if getattr(self, "aoi_count_text", None):
            self.aoi_count_text.set(f"AOI Points: {len(self.area_of_interest_points)}")

    # -------------------------
    # Ground control point table
    # -------------------------
    def toggle_gcp_table(self):
        if not self.gcp_table_frame:
            return
        if self.gcp_table_frame.winfo_ismapped():
            self.hide_gcp_table()
        else:
            self.show_gcp_table()

    def show_gcp_table(self):
        if self.gcp_table_frame:
            self.gcp_table_frame.grid()
            if self.gcp_table_panel:
                self.gcp_table_panel.refresh_checkbox_positions()

    def hide_gcp_table(self):
        if self.gcp_table_frame:
            self.gcp_table_frame.grid_remove()

    def reset_gcp_table(self):
        if self.gcp_table_panel:
            self.gcp_table_panel.clear_rows()
        self.ref_points = []
        self.georef_solution_method = None
        self.synthetic_control_points = None
        self.georef_mode = "standard"
        self.update_info_label()
        self.update_georef_inputs()
        self._update_gcp_method_label(self.georef_solution_method)

    def add_reference_point(self, pixel_x, pixel_y, map_x, map_y):
        self.georef_mode = "standard"
        self._update_gcp_method_label(self.georef_solution_method)
        self.ref_points.append((pixel_x, pixel_y, map_x, map_y))
        if self.gcp_table_panel:
            self.gcp_table_panel.add_gcp_row(
                len(self.ref_points),
                pixel_x,
                pixel_y,
                map_x,
                map_y,
            )
        self.update_georef_inputs()
        self.update_info_label()

    def _on_gcp_rows_changed(self, _rows=None):
        self.update_georef_inputs()

    def _on_toggle_gcp_units(self):
        if self.gcp_table_panel:
            self.gcp_table_panel.set_metric_display_mode(
                self.gcp_show_map_units_var.get(), self.projection_units or "map units"
            )
        self.update_georef_inputs()

    def update_gcp_table_units(self):
        if self.gcp_table_panel:
            self.gcp_table_panel.set_metric_display_mode(
                self.gcp_show_map_units_var.get(), self.projection_units or "map units"
            )

    def reset_georef_inputs(self):
        self.georef_inputs = Inputs()
        self.update_georef_inputs()

    def update_georef_inputs(self):
        inputs = getattr(self, "georef_inputs", None) or Inputs()
        zoom_widget = getattr(self, "zoom_widget", None)
        if zoom_widget:
            inputs.ncols = zoom_widget.imwidth
            inputs.nrows = zoom_widget.imheight
        inputs.image_path = self.current_image_path

        all_gcps = []
        enabled_gcps = []
        if self.gcp_table_panel:
            all_gcps = self.gcp_table_panel.get_all_gcps()
            enabled_gcps = [g for g in all_gcps if g.get("enabled")]
        inputs.gcps = enabled_gcps
        if enabled_gcps:
            first_gcp = enabled_gcps[0]
            inputs.i1 = first_gcp["image_i"]
            inputs.j1 = first_gcp["image_j"]
            inputs.X1 = first_gcp["map_x"]
            inputs.Y1 = first_gcp["map_y"]
        inputs.use_ls = len(enabled_gcps) >= 3 and self.georef_mode != "synthetic"

        if getattr(self, "Dm_scale", None) is not None:
            inputs.Dm_scale = self.Dm_scale
        if getattr(self, "i_sb0", None) is not None:
            inputs.i_sb0 = self.i_sb0
        if getattr(self, "j_sb0", None) is not None:
            inputs.j_sb0 = self.j_sb0
        if getattr(self, "i_sb1", None) is not None:
            inputs.i_sb1 = self.i_sb1
        if getattr(self, "j_sb1", None) is not None:
            inputs.j_sb1 = self.j_sb1

        map_units_per_pixel = getattr(self, "map_units_per_pixel", None)
        if map_units_per_pixel is None and getattr(self, "Dm_scale", None) is not None:
            if len(self.scale_line_points) >= 2:
                dx_scale = self.scale_line_points[1][0] - self.scale_line_points[0][0]
                dy_scale = self.scale_line_points[1][1] - self.scale_line_points[0][1]
                pixel_distance = math.hypot(dx_scale, dy_scale)
                if pixel_distance > 0:
                    map_units_per_pixel = self.Dm_scale / pixel_distance
                    self.map_units_per_pixel = map_units_per_pixel
        inputs.map_units_per_pixel = map_units_per_pixel

        if getattr(self, "azimuth_inputs", None):
            for key, value in self.azimuth_inputs.items():
                setattr(inputs, key, value)

        allow_synthetic = getattr(self, "georef_mode", "standard") == "synthetic"
        A, q, ctr, solution_method = solve_affine_from_inputs(inputs, allow_synthetic=allow_synthetic)
        self.georef_solution_method = solution_method
        self.synthetic_control_points = ctr
        self._update_gcp_table_for_solution(ctr, solution_method)
        self._update_gcp_method_label(solution_method)

        display_gcps = all_gcps
        display_enabled_gcps = enabled_gcps
        if self.gcp_table_panel:
            display_gcps = self.gcp_table_panel.get_all_gcps()
            display_enabled_gcps = [g for g in display_gcps if g.get("enabled")]

        metrics = {}
        if self.gcp_table_panel:
            metrics = calculate_gcp_pixel_residuals(display_gcps, A, q)
            self.gcp_table_panel.update_gcp_metrics(
                metrics,
                use_map_units=self.gcp_show_map_units_var.get(),
                map_unit_label=self.projection_units or "map units",
            )

        residual_rms_px = None
        residual_rms_map = None
        if A is not None and q is not None and display_enabled_gcps:
            residual_px_values = []
            residual_map_values = []
            for gcp in display_enabled_gcps:
                metric = metrics.get(int(gcp["id"])) if self.gcp_table_panel else None
                if metric and metric.get("residual_px") is not None:
                    residual_px_values.append(metric["residual_px"])
                if metric and metric.get("residual_map") is not None:
                    residual_map_values.append(metric["residual_map"])
            if residual_px_values:
                residual_rms_px = math.sqrt(sum(v ** 2 for v in residual_px_values) / len(residual_px_values))
            if residual_map_values:
                residual_rms_map = math.sqrt(sum(v ** 2 for v in residual_map_values) / len(residual_map_values))

        use_map_units = self.gcp_show_map_units_var.get()
        residual_units_label = "px"
        residual_rms_value = residual_rms_px
        if use_map_units and residual_rms_map is not None:
            residual_rms_value = residual_rms_map
            residual_units_label = self.projection_units or "map units"
        elif residual_rms_px is not None:
            residual_units_label = "px"

        self._update_georef_info_text(
            A,
            q,
            len(display_enabled_gcps),
            len(display_gcps),
            residual_rms_value,
            residual_units_label,
        )

        self.affine_matrix = A
        self.translation_vector = q

        self.update_area_of_interest_map_coords()
        if getattr(self, "actions", None):
            self.actions._update_gcp_marker_overlays()

        self.georef_inputs = inputs

    def _update_georef_info_text(self, A, q, enabled_count, all_count, residual_rms=None, residual_units="px"):
        if A is None or q is None:
            if enabled_count == 0:
                self.georef_info_text.set("Add GCPs to solve least-squares affine")
            elif enabled_count < 3:
                self.georef_info_text.set("Enable 3+ GCPs to solve least-squares affine")
            else:
                self.georef_info_text.set("Affine solution not available")
            return

        a00, a01 = A[0, 0], A[0, 1]
        a10, a11 = A[1, 0], A[1, 1]
        q0, q1 = q[0], q[1]
        info_lines = [
            f"GCPs: {enabled_count}/{all_count} (enabled/total)",
            "Affine matrix A:",
            f"[{a00:.6f}  {a01:.6f}]",
            f"[{a10:.6f}  {a11:.6f}]",
            "Translation vector q:",
            f"[{q0:.6f}, {q1:.6f}]",
        ]
        if residual_rms is not None:
            info_lines.append(f"RMS error: {residual_rms:.3f} {residual_units}")
        self.georef_info_text.set("\n".join(info_lines))

    def predict_map_coordinates(self, pixel_x, pixel_y):
        if self.affine_matrix is None or self.translation_vector is None:
            return None
        try:
            ij = np.array([float(pixel_x), float(pixel_y)])
            XY = self.affine_matrix @ ij + self.translation_vector
            return XY[0], XY[1]
        except Exception:
            return None

    def update_area_of_interest_map_coords(self):
        points = getattr(self, "area_of_interest_points", []) or []
        if not points:
            self.area_of_interest_map_coords = []
            self._update_area_of_interest_label()
            self._update_area_of_interest_visibility_control()
            return

        if self.affine_matrix is None or self.translation_vector is None:
            self.area_of_interest_map_coords = [None for _ in points]
            self._update_area_of_interest_label()
            self._update_area_of_interest_visibility_control()
            return

        try:
            transformed = apply_affine(self.affine_matrix, self.translation_vector, np.array(points, float))
            self.area_of_interest_map_coords = [tuple(map(float, pt)) for pt in transformed]
        except Exception:
            self.area_of_interest_map_coords = [None for _ in points]

        self._update_area_of_interest_label()
        self._update_area_of_interest_visibility_control()

    def _update_area_of_interest_label(self):
        lines = []
        for idx, (px, py) in enumerate(self.area_of_interest_points, start=1):
            map_coords = None
            if idx - 1 < len(self.area_of_interest_map_coords):
                map_coords = self.area_of_interest_map_coords[idx - 1]
            pixel_text = f"px=({px:.1f}, {py:.1f})"
            map_text = "n/a"
            if map_coords is not None:
                map_text = f"({map_coords[0]:.3f}, {map_coords[1]:.3f})"
            lines.append(f"{idx:>3}: {pixel_text}  map={map_text}")
        info_text = "\n".join(lines) if lines else "No area of interest points."
        if getattr(self, "aoi_info_textbox", None):
            self.aoi_info_textbox.config(state=tk.NORMAL)
            self.aoi_info_textbox.delete("1.0", tk.END)
            self.aoi_info_textbox.insert("1.0", info_text)
            self.aoi_info_textbox.config(state=tk.DISABLED)

    def _update_area_of_interest_visibility_control(self):
        if not getattr(self, "aoi_visibility_check", None):
            return
        has_aoi = len(getattr(self, "area_of_interest_points", [])) >= 3
        if has_aoi:
            self.aoi_visibility_check.state(["!disabled"])
        else:
            self.aoi_visibility_var.set(True)
            self.aoi_visibility_check.state(["disabled"])
            self.toggle_area_of_interest_visibility()

    def toggle_area_of_interest_visibility(self):
        zoom_widget = getattr(self, "zoom_widget", None)
        if not zoom_widget:
            return
        shape_item = getattr(self, "area_of_interest_shape_item", None)
        if not shape_item:
            return
        try:
            desired_state = "normal" if self.aoi_visibility_var.get() else "hidden"
            zoom_widget.canvas.itemconfigure(shape_item, state=desired_state)
        except Exception:
            pass

    def _update_gcp_table_for_solution(self, ctr, solution_method):
        if not self.gcp_table_panel:
            return
        if solution_method == "synthetic" and ctr:
            self.gcp_table_panel.clear_rows()
            points = [
                ("P1", ctr.get("P1_img"), ctr.get("P1_map")),
                ("P2", ctr.get("P2_img"), ctr.get("P2_map")),
                ("P3", ctr.get("P3_img"), ctr.get("P3_map")),
            ]
            for idx, (_label, img_pt, map_pt) in enumerate(points, start=1):
                if not img_pt or not map_pt:
                    continue
                self.gcp_table_panel.add_gcp_row(
                    idx,
                    img_pt[0],
                    img_pt[1],
                    map_pt[0],
                    map_pt[1],
                    enabled=True,
                    disabled=True,
                )
        elif solution_method == "least_squares":
            self.gcp_table_panel.refresh_checkbox_positions()

    def _update_gcp_method_label(self, solution_method):
        if not getattr(self, "gcp_method_label", None):
            return
        label_text = "Method: —"
        if getattr(self, "georef_mode", None) == "synthetic":
            label_text = "Method: Synthetic (Scale + Azimuth)"
        elif solution_method == "least_squares" or getattr(self, "georef_mode", None) == "standard":
            label_text = "Method: Standard GCPs"
        self.gcp_method_label.config(text=label_text)

    # -------------------------
    # Action delegation
    # -------------------------
    def open_file(self):
        self.actions.open_file()

    def zoom_full_extent(self):
        self.actions.zoom_full_extent()

    def zoom_1_1(self):
        self.actions.zoom_1_1()

    def zoom_in(self):
        self.actions.zoom_in()

    def zoom_out(self):
        self.actions.zoom_out()

    def set_scale(self):
        self.actions.set_scale()

    def set_projection(self):
        self.actions.set_projection()

    def _on_left_click(self, event):
        return self.actions.on_left_click(event)

    def define_ground_control_point(self):
        self.actions.define_ground_control_point()

    def add_ground_control_point(self, event):
        return self.actions.add_ground_control_point(event)

    def define_ground_control_azimuth(self):
        self.actions.define_ground_control_azimuth()

    def draw_area_of_interest(self):
        self.actions.draw_area_of_interest()

    def draw_area_of_interest_from_extent(self):
        self.actions.draw_area_of_interest_from_extent()

    def add_area_of_interest_point(self, event):
        return self.actions.add_area_of_interest_point(event)

    def save_georef_info(self):
        self.actions.save_georef_info()


def main():
    """Launch the desktop application."""
    mp.freeze_support()
    try:
        mp.set_start_method("spawn", force=True)
    except RuntimeError:
        pass

    app = GeoRefApp()
    app.mainloop()


if __name__ == "__main__":
    main()
