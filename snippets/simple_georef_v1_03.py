"""
merged_georef_with_zoompan.py — v1.03-baseline-stable

- Polished, stable baseline with perfected Full Extent centering
- Consistent terminology: "Add reference point", "Define bounding box"
- Single zoom system (canvas.scale), no drift
- Middle-mouse pan (hand cursor), Space+Drag pan, wheel zoom
- 1:1 zoom preserves current view center (Z1)
- Status label shows Zoom and Origin (image px, top-left of view)
"""

import math
import warnings
import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox
from tkinter import ttk
from PIL import Image, ImageTk
import subprocess
import os
from pyproj import CRS


# ---------------------------
# Coordinate System functions
# ---------------------------
def epsg_pyproj(crs_id):
    """Return (CRS name, unit) for a given EPSG/WKID using pyproj; print details."""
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
    except Exception as e:
        print(f"An error has occurred: {e.args[0]}")


# ---------------------------
# AutoScrollbar
# ---------------------------
class AutoScrollbar(ttk.Scrollbar):
    """Adapted from code by foobar167: manual_image_annotation1/polygon/gui_autoscrollbar.py

    A scrollbar that hides itself if it's not needed. Works only for grid geometry."""

    def set(self, lo, hi):
        if float(lo) <= 0.0 and float(hi) >= 1.0:
            self.grid_remove()
        else:
            self.grid()
            ttk.Scrollbar.set(self, lo, hi)

    def pack(self, **kw):
        raise tk.TclError('Cannot use pack with ' + self.__class__.__name__)

    def place(self, **kw):
        raise tk.TclError('Cannot use place with ' + self.__class__.__name__)


# ---------------------------
# ZoomPanCanvas (adapted from CanvasImage)
# ---------------------------
class ZoomPanCanvas(ttk.Frame):
    """Adapted from code by foobar167: manual_image_annotation1/polygon/gui_canvas.py

    Reusable zoom/pan canvas adapted from CanvasImage script.
    Usage:
        z = ZoomPanCanvas(parent, path)
        z.grid(row=0, column=0, sticky="nsew")
        # access the tk.Canvas with z.canvas
        # convert canvas event coords to original image pixels:
        px, py = z.canvas_to_image_coords(event.x, event.y)
    """
    def __init__(self, placeholder, path):
        # PUBLIC
        self.status_label = None
        self.imscale = 1.0
        self.min_imscale = None
        self.max_imscale = 10.0
        self.path = path
        # CONFIG
        self.__delta = 1.3
        self.__filter = Image.LANCZOS
        self.__previous_state = 0
        self.__huge = False
        self.__huge_size = 14000
        self.__band_width = 1024

        # Frame + scrollbars
        self.__imframe = ttk.Frame(placeholder)
        hbar = AutoScrollbar(self.__imframe, orient='horizontal')
        vbar = AutoScrollbar(self.__imframe, orient='vertical')
        hbar.grid(row=1, column=0, sticky='we')
        vbar.grid(row=0, column=1, sticky='ns')

        # Canvas
        self.canvas = tk.Canvas(
            self.__imframe,
            highlightthickness=0,
            xscrollcommand=hbar.set,
            yscrollcommand=vbar.set,
            bg='gray'
        )
        self.canvas.grid(row=0, column=0, sticky='nswe')
        self.__imframe.rowconfigure(0, weight=1)
        self.__imframe.columnconfigure(0, weight=1)
        hbar.configure(command=self.__scroll_x)
        vbar.configure(command=self.__scroll_y)

        # Events
        self.canvas.bind('<Configure>', lambda e: self.__show_image())
        self.canvas.bind('<MouseWheel>', self.__wheel)   # Windows/macOS
        self.canvas.bind('<Button-4>', self.__wheel)     # Linux up
        self.canvas.bind('<Button-5>', self.__wheel)     # Linux down
        self.canvas.bind('<space>', self._spacebar_down)
        self.canvas.bind('<KeyRelease-space>', self._spacebar_up)
        self.canvas.bind_all('<Control-0>', self._fit_to_window)
        self.canvas.bind_all('<Control-1>', self._reset_zoom)
        self.canvas.bind('<Button-3>', self._show_context_menu)
        self.canvas.bind('<Configure>', self._update_status_label, add='+')
        self.canvas.bind('<ButtonRelease-1>', self._update_status_label)
        self.canvas.bind('<ButtonRelease-2>', self._update_status_label)
        self.canvas.bind('<ButtonRelease-3>', self._update_status_label)
        self.canvas.bind('<MouseWheel>', self._update_status_label, add='+')

        # Middle-mouse pan (P1)
        self.canvas.bind('<ButtonPress-2>', self.__move_from)
        self.canvas.bind('<B2-Motion>', self.__move_to)
        self.canvas.bind('<ButtonRelease-2>', lambda e: self.canvas.config(cursor=''))

        # Keyboard arrows / page scroll
        self.canvas.bind('<Key>', lambda e: self.canvas.after_idle(self.__keystroke, e))

        # Image load
        Image.MAX_IMAGE_PIXELS = 1000000000
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            self.__image = Image.open(self.path)
        self.imwidth, self.imheight = self.__image.size

        # Huge image support
        if self.imwidth * self.imheight > self.__huge_size * self.__huge_size and \
           getattr(self.__image, "tile", None) and self.__image.tile[0][0] == 'raw':
            self.__huge = True
            self.__offset = self.__image.tile[0][2]
            self.__tile = [
                self.__image.tile[0][0],
                [0, 0, self.imwidth, 0],
                self.__offset,
                self.__image.tile[0][3]
            ]

        self.__min_side = min(self.imwidth, self.imheight)
        self.__pyramid = [self.smaller()] if self.__huge else [Image.open(self.path)]
        self.__ratio = max(self.imwidth, self.imheight) / self.__huge_size if self.__huge else 1.0
        self.__curr_img = 0
        self.__scale = self.imscale * self.__ratio
        self.__reduction = 2

        # Build image pyramid
        w, h = self.__pyramid[-1].size
        while w > 512 and h > 512:
            w /= self.__reduction
            h /= self.__reduction
            self.__pyramid.append(self.__pyramid[-1].resize((int(w), int(h)), self.__filter))

        # Container rectangle (image bounds in canvas coords)
        self.container = self.canvas.create_rectangle((0, 0, self.imwidth, self.imheight), width=0)
        self.canvas.focus_set()
        self._update_status_label()

    # --- Pyramid helper for huge images ---
    def smaller(self):
        w1, h1 = float(self.imwidth), float(self.imheight)
        w2, h2 = float(self.__huge_size), float(self.__huge_size)
        ar1 = w1 / h1
        ar2 = w2 / h2
        if ar1 == ar2:
            image = Image.new('RGB', (int(w2), int(h2)))
            k = h2 / h1
            w = int(w2)
        elif ar1 > ar2:
            image = Image.new('RGB', (int(w2), int(w2 / ar1)))
            k = h2 / w1
            w = int(w2)
        else:
            image = Image.new('RGB', (int(h2 * ar1), int(h2)))
            k = h2 / h1
            w = int(h2 * ar1)
        i = 0
        while i < self.imheight:
            band = min(self.__band_width, self.imheight - i)
            self.__tile[1][3] = band
            self.__tile[2] = self.__offset + self.imwidth * i * 3
            self.__image.close()
            self.__image = Image.open(self.path)
            self.__image.size = (self.imwidth, band)
            self.__image.tile = [self.__tile]
            cropped = self.__image.crop((0, 0, self.imwidth, band))
            image.paste(cropped.resize((w, int(band * k) + 1), self.__filter), (0, int(i * k)))
            i += band
        return image

    # --- Frame/grid lifecycle ---
    def grid(self, **kw):
        self.__imframe.grid(**kw)
        self.__imframe.grid(sticky='nswe')

    def destroy(self):
        try:
            self.__image.close()
        except Exception:
            pass
        for im in getattr(self, "_ZoomPanCanvas__pyramid", []):
            try:
                im.close()
            except Exception:
                pass
        try:
            self.canvas.destroy()
        except Exception:
            pass
        try:
            self.__imframe.destroy()
        except Exception:
            pass

    # --- Scroll + redraw ---
    def __scroll_x(self, *args, **kwargs):
        self.canvas.xview(*args)
        self.__show_image()
        self._update_status_label()

    def __scroll_y(self, *args, **kwargs):
        self.canvas.yview(*args)
        self.__show_image()
        self._update_status_label()

    # --- Core redraw for visible region ---
    def __show_image(self):
        box_image = self.canvas.coords(self.container)
        box_canvas = (self.canvas.canvasx(0),
                      self.canvas.canvasy(0),
                      self.canvas.canvasx(self.canvas.winfo_width()),
                      self.canvas.canvasy(self.canvas.winfo_height()))
        box_img_int = tuple(map(int, box_image))
        box_scroll = [
            min(box_img_int[0], box_canvas[0]),
            min(box_img_int[1], box_canvas[1]),
            max(box_img_int[2], box_canvas[2]),
            max(box_img_int[3], box_canvas[3]),
        ]
        if box_scroll[0] == box_canvas[0] and box_scroll[2] == box_canvas[2]:
            box_scroll[0] = box_img_int[0]
            box_scroll[2] = box_img_int[2]
        if box_scroll[1] == box_canvas[1] and box_scroll[3] == box_canvas[3]:
            box_scroll[1] = box_img_int[1]
            box_scroll[3] = box_img_int[3]
        self.canvas.configure(scrollregion=tuple(map(int, box_scroll)))

        x1 = max(box_canvas[0] - box_image[0], 0)
        y1 = max(box_canvas[1] - box_image[1], 0)
        x2 = min(box_canvas[2], box_image[2]) - box_image[0]
        y2 = min(box_canvas[3], box_image[3]) - box_image[1]
        if int(x2 - x1) > 0 and int(y2 - y1) > 0:
            if self.__huge and self.__curr_img < 0:
                h = int((y2 - y1) / self.imscale)
                self.__tile[1][3] = h
                self.__tile[2] = self.__offset + self.imwidth * int(y1 / self.imscale) * 3
                self.__image.close()
                self.__image = Image.open(self.path)
                self.__image.size = (self.imwidth, h)
                self.__image.tile = [self.__tile]
                image = self.__image.crop((int(x1 / self.imscale), 0, int(x2 / self.imscale), h))
            else:
                image = self.__pyramid[max(0, self.__curr_img)].crop(
                    (int(x1 / self.__scale), int(y1 / self.__scale),
                     int(x2 / self.__scale), int(y2 / self.__scale))
                )
            imagetk = ImageTk.PhotoImage(image.resize((int(x2 - x1), int(y2 - y1)), self.__filter))
            imageid = self.canvas.create_image(
                max(box_canvas[0], box_img_int[0]),
                max(box_canvas[1], box_img_int[1]),
                anchor='nw',
                image=imagetk
            )
            self.canvas.lower(imageid)
            self.canvas.imagetk = imagetk  # keep ref

    # --- Panning ---
    def __move_from(self, event):
        self.canvas.scan_mark(event.x, event.y)
        self.canvas.config(cursor='hand2')

    def __move_to(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        self.__show_image()
        self._update_status_label()

    def _clamp_imscale(self, value):
        if value is None:
            return self.imscale
        if self.min_imscale is not None:
            value = max(self.min_imscale, value)
        if self.max_imscale is not None:
            value = min(self.max_imscale, value)
        return max(1e-9, value)

    # --- Helpers ---
    def outside(self, x, y):
        bbox = self.canvas.coords(self.container)
        return not (bbox[0] < x < bbox[2] and bbox[1] < y < bbox[3])

    # --- Wheel zoom (cursor-centered) ---
    def __wheel(self, event):
        x = self.canvas.canvasx(getattr(event, 'x', self.canvas.winfo_width() / 2))
        y = self.canvas.canvasy(getattr(event, 'y', self.canvas.winfo_height() / 2))
        if self.outside(x, y):
            return
        old_imscale = self.imscale
        proposed_imscale = old_imscale
        if getattr(event, "num", None) == 5 or getattr(event, "delta", 0) == -120:
            candidate = old_imscale / self.__delta
            if self.min_imscale is None and round(self.__min_side * candidate) < 30:
                candidate = old_imscale
            proposed_imscale = candidate
        elif getattr(event, "num", None) == 4 or getattr(event, "delta", 0) == 120:
            candidate = old_imscale * self.__delta
            i = min(self.canvas.winfo_width(), self.canvas.winfo_height()) >> 1
            if i >= candidate:
                proposed_imscale = candidate
        proposed_imscale = self._clamp_imscale(proposed_imscale)
        if abs(proposed_imscale - old_imscale) < 1e-9:
            return
        scale = proposed_imscale / old_imscale
        self.imscale = proposed_imscale
        k = self.imscale * self.__ratio
        self.__curr_img = min((-1) * int(math.log(k, self.__reduction)), len(self.__pyramid) - 1)
        self.__scale = k * math.pow(self.__reduction, max(0, self.__curr_img))
        self.canvas.scale('all', x, y, scale, scale)
        self.__show_image()
        self._update_status_label()

    # --- Keyboard scrolling ---
    def __keystroke(self, event):
        if event.state - self.__previous_state == 4:
            return
        self.__previous_state = event.state
        if event.keycode in [68, 39, 102]:      # D / Right / Numpad6
            self.__scroll_x('scroll', 1, 'unit', event=event)
        elif event.keycode in [65, 37, 100]:    # A / Left / Numpad4
            self.__scroll_x('scroll', -1, 'unit', event=event)
        elif event.keycode in [87, 38, 104]:    # W / Up / Numpad8
            self.__scroll_y('scroll', -1, 'unit', event=event)
        elif event.keycode in [83, 40, 98]:     # S / Down / Numpad2
            self.__scroll_y('scroll', 1, 'unit', event=event)
        self._update_status_label()

    # --- Spacebar temporary pan (Left mouse) ---
    def _spacebar_down(self, event):
        self.canvas.bind('<ButtonPress-1>', self.__move_from)
        self.canvas.bind('<B1-Motion>', self.__move_to)
        self.canvas.config(cursor='hand2')

    def _spacebar_up(self, event):
        self.canvas.unbind('<ButtonPress-1>')
        self.canvas.unbind('<B1-Motion>')
        self.canvas.config(cursor='')
        # restore app's left-click handler if provided
        if hasattr(self, "_on_left_click") and callable(self._on_left_click):
            self.canvas.bind('<Button-1>', self._on_left_click)
        else:
            self.canvas.unbind('<Button-1>')
        self._update_status_label()

    # --- Fit to window (same as Full Extent) ---
    def _fit_to_window(self, event=None):
        if hasattr(self, "zoom_full_extent"):
            self.zoom_full_extent()
        self._update_status_label()

    # --- Zoom 1:1 (Z1 behavior: preserve center pixel) ---
    def _reset_zoom(self, event=None):
        if not hasattr(self, "canvas") or not hasattr(self, "container"):
            return
        z = self
        canvas = z.canvas
        canvas.update_idletasks()
        cx = canvas.canvasx(canvas.winfo_width() / 2.0)
        cy = canvas.canvasy(canvas.winfo_height() / 2.0)
        if z.imscale == 0:
            return
        target_imscale = z._clamp_imscale(1.0)
        factor = target_imscale / z.imscale
        if abs(factor - 1.0) < 1e-9:
            z._update_status_label()
            return
        canvas.scale('all', cx, cy, factor, factor)
        z.imscale = target_imscale
        k = z.imscale * z.__ratio
        z.__curr_img = min((-1) * int(math.log(k, z.__reduction)), len(z.__pyramid) - 1)
        z.__scale = k * math.pow(z.__reduction, max(0, z.__curr_img))
        z.__show_image()
        self._update_status_label()

    # --- Context menu ---
    def _show_context_menu(self, event):
        """Context menu with Full Extent and 1:1 zoom options."""
        menu = tk.Menu(self.canvas, tearoff=0)

        # Always add Zoom to Full Extent, delegate to app if available
        def _zoom_full_extent_cmd():
            # Try app callback first
            if hasattr(self, "app_ref") and hasattr(self.app_ref, "zoom_full_extent"):
                self.app_ref.zoom_full_extent()
            elif hasattr(self, "zoom_full_extent"):
                self.zoom_full_extent()
            else:
                messagebox.showwarning("Unavailable", "Zoom Full Extent not available.")

        def _zoom_reset_cmd():
            if hasattr(self, "_reset_zoom"):
                self._reset_zoom()

        menu.add_command(label="Zoom to Full Extent", command=_zoom_full_extent_cmd)
        menu.add_command(label="Zoom 1:1 (100%)", command=_zoom_reset_cmd)
        menu.tk_popup(event.x_root, event.y_root)
        self._update_status_label()

    # --- Status label (Zoom % and Origin) ---
    def _update_status_label(self, event=None):
        if not hasattr(self, "container"):
            return
        zoom_percent = round(self.imscale * 100, 1) if hasattr(self, "imscale") else 100.0
        viewport = self.get_viewport_image_bounds()
        if viewport:
            img_x0, img_y0, _, _ = viewport
            img_x0 = int(round(img_x0))
            img_y0 = int(round(img_y0))
        else:
            img_x0 = img_y0 = 0
        msg = (f"Zoom: {zoom_percent:.1f}% | Origin (img px): "
               f"({img_x0}, {img_y0}) | Viewport: {int(self.canvas.winfo_width())}×{int(self.canvas.winfo_height())}")
        if self.status_label:
            try:
                self.status_label.config(text=msg)
            except Exception:
                pass
        if hasattr(self, "app_ref") and hasattr(self.app_ref, "update_thumbnail_viewport"):
            try:
                self.app_ref.update_thumbnail_viewport()
            except Exception:
                pass

    def get_viewport_image_bounds(self):
        if not hasattr(self, "container"):
            return None
        box = self.canvas.coords(self.container)
        if not box:
            return None
        disp_w = max(1e-9, box[2] - box[0])
        disp_h = max(1e-9, box[3] - box[1])
        x0c = self.canvas.canvasx(0)
        y0c = self.canvas.canvasy(0)
        x1c = self.canvas.canvasx(self.canvas.winfo_width())
        y1c = self.canvas.canvasy(self.canvas.winfo_height())
        img_x0 = (x0c - box[0]) * self.imwidth / disp_w
        img_y0 = (y0c - box[1]) * self.imheight / disp_h
        img_x1 = (x1c - box[0]) * self.imwidth / disp_w
        img_y1 = (y1c - box[1]) * self.imheight / disp_h
        img_x0 = max(0.0, min(self.imwidth, img_x0))
        img_y0 = max(0.0, min(self.imheight, img_y0))
        img_x1 = max(0.0, min(self.imwidth, img_x1))
        img_y1 = max(0.0, min(self.imheight, img_y1))
        if img_x1 < img_x0:
            img_x1 = img_x0
        if img_y1 < img_y0:
            img_y1 = img_y0
        return (img_x0, img_y0, img_x1, img_y1)

    # --- Coord transforms ---
    def canvas_to_image_coords(self, event_x, event_y):
        cx = self.canvas.canvasx(event_x)
        cy = self.canvas.canvasy(event_y)
        box = self.canvas.coords(self.container)
        disp_width = box[2] - box[0]
        disp_height = box[3] - box[1]
        img_x = (cx - box[0]) * self.imwidth / disp_width
        img_y = (cy - box[1]) * self.imheight / disp_height
        img_x = max(0, min(self.imwidth - 1, int(round(img_x))))
        img_y = max(0, min(self.imheight - 1, int(round(img_y))))
        return img_x, img_y

    def image_to_canvas_coords(self, img_x, img_y):
        box = self.canvas.coords(self.container)
        disp_width = box[2] - box[0]
        disp_height = box[3] - box[1]
        cx = box[0] + img_x * disp_width / self.imwidth
        cy = box[1] + img_y * disp_height / self.imheight
        return cx, cy

    # --- Programmatic zoom used by menu Zoom In/Out ---
    def zoom_at_canvas_center(self, factor):
        cx = self.canvas.canvasx(self.canvas.winfo_width() / 2)
        cy = self.canvas.canvasy(self.canvas.winfo_height() / 2)
        old_imscale = self.imscale
        new_imscale = self._clamp_imscale(old_imscale * factor)
        if abs(new_imscale - old_imscale) < 1e-9:
            self._update_status_label()
            return
        actual_factor = new_imscale / old_imscale
        self.imscale = new_imscale
        k = self.imscale * self.__ratio
        self.__curr_img = min((-1) * int(math.log(k, self.__reduction)), len(self.__pyramid) - 1)
        self.__scale = k * math.pow(self.__reduction, max(0, self.__curr_img))
        self.canvas.scale('all', cx, cy, actual_factor, actual_factor)
        self.__show_image()
        self._update_status_label()


# ---------------------------
# Main Application
# ---------------------------
class GeoRefApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Georeference Application")
        self.geometry("1024x768")
        self.option_add('*tearOff', False)

        # App state
        self.current_image_path = None
        self.zoom_widget = None
        self.ref_points = []      # (pixel_x, pixel_y, map_x, map_y)
        self.bounding_box_points = []

        # UI
        self.create_menus()
        self.create_widgets()

        # click mode: None / "reference_point" / "bounding_box"
        self._click_mode = None

    def create_menus(self):
        menubar = tk.Menu(self)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open Image...", command=self.open_file, accelerator='Ctrl+O')
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.quit, accelerator='Alt+F4')  # System command, no binding needed
        menubar.add_cascade(label="File", menu=file_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="Zoom to Full Extent", command=self.zoom_full_extent, accelerator='Ctrl+0')
        view_menu.add_command(label="Zoom 1:1 resolution", command=self.zoom_1_1, accelerator='Shift+Ctrl+0')
        view_menu.add_command(label="Zoom in", command=self.zoom_in, accelerator='+')
        view_menu.add_command(label="Zoom out", command=self.zoom_out, accelerator='-')
        menubar.add_cascade(label="View", menu=view_menu)

        georef_menu = tk.Menu(menubar, tearoff=0)
        georef_menu.add_command(label="Add reference point", command=self.define_reference_point)
        georef_menu.add_command(label="Define bounding box", command=self.define_bounding_box)
        georef_menu.add_separator()
        georef_menu.add_command(label="Set scale", command=self.set_scale)
        georef_menu.add_command(label="Set Projection", command=self.set_projection)
        georef_menu.add_separator()
        georef_menu.add_command(label="Save georeferencing info", command=self.save_georef_info)
        menubar.add_cascade(label="Georeference", menu=georef_menu)

        self.config(menu=menubar)

    def create_widgets(self):
        # Main frame to host the ZoomPanCanvas
        self.main_frame = ttk.Frame(self)
        self.main_frame.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.main_frame.rowconfigure(0, weight=1)
        self.main_frame.columnconfigure(0, weight=1)

        # Thumbnail on the right
        self.thumbnail_frame = ttk.Frame(self, width=260)
        self.thumbnail_frame.grid(row=0, column=1, sticky="ns")
        self.thumbnail_canvas = tk.Canvas(self.thumbnail_frame, width=240, height=240, bg="black")
        self.thumbnail_canvas.pack(padx=5, pady=5)
        self.thumbnail_canvas_image_id = None
        self.thumbnail_placeholder_text_id = self.thumbnail_canvas.create_text(
            120, 120, text="Thumbnail will appear here", fill="white"
        )
        self.thumbnail_viewport_rect = self.thumbnail_canvas.create_rectangle(
            0, 0, 0, 0, outline="red", width=2
        )
        self.thumbnail_scale_factors = (1.0, 1.0)
        self.thumbnail_offset = (0.0, 0.0)
        self.thumbnail_original_size = (1, 1)

        # Floating info label (upper-right)
        self.info_label = ttk.Label(self, text="", anchor="ne", background="yellow")
        self.info_label.place(relx=1.0, rely=0.0, anchor="ne")

    # -------------------------
    # File / Image functions
    # -------------------------
    def open_file(self):
        filetypes = [("Image files", "*.tif *.tiff *.png *.jpg *.jpeg *.pdf")]
        filename = filedialog.askopenfilename(title="Open file", filetypes=filetypes)
        if not filename:
            return
        ext = os.path.splitext(filename)[1].lower()
        if ext == ".pdf":
            tmp_file = "temp_converted.png"
            try:
                subprocess.check_call(["convert", filename, tmp_file])
                filename = tmp_file
            except Exception as e:
                messagebox.showerror("Error", f"PDF conversion failed:\r\n{e}")
                return

        # Destroy previous zoom widget if exists
        if self.zoom_widget:
            try:
                self.zoom_widget.destroy()
            except Exception:
                pass
            self.zoom_widget = None

        # Create ZoomPanCanvas with the selected file
        try:
            self.zoom_widget = ZoomPanCanvas(self.main_frame, filename)
            self.zoom_widget.app_ref = self
            self.zoom_widget.grid(row=0, column=0, sticky="nsew")
            self.current_image_path = filename

            # Zoom widget
            #self.zoom_widget.zoom_full_extent = self.zoom_full_extent()

            # Thumbnail
            self.generate_thumbnail(filename)

            # Left-click handler (coordinates / add modes)
            self.zoom_widget.canvas.bind("<Button-1>", self._on_left_click)
            self.zoom_widget._on_left_click = self._on_left_click  # let canvas restore this after space-pan
            self.update_info_label()

            # Status label at bottom
            self.status_label = ttk.Label(self.main_frame, text="Ready", anchor="w", font=("TkDefaultFont", 9))
            self.status_label.grid(row=1, column=0, sticky="ew")
            self.zoom_widget.status_label = self.status_label

            # Initial fit only once (no auto-refit on resize)
            self.after(100, lambda: self.zoom_full_extent())

        except Exception as e:
            print("main_frame:", self.main_frame, "type:", type(self.main_frame))
            messagebox.showerror("Error", f"Cannot open image:\r\n{e}")
            return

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
        except Exception as e:
            if self.thumbnail_canvas_image_id:
                self.thumbnail_canvas.delete(self.thumbnail_canvas_image_id)
                self.thumbnail_canvas_image_id = None
            if not self.thumbnail_placeholder_text_id:
                self.thumbnail_placeholder_text_id = self.thumbnail_canvas.create_text(
                    120, 120, text="Thumbnail failed", fill="white"
                )
            self.thumbnail_canvas.itemconfig(self.thumbnail_placeholder_text_id, text=f"Thumbnail failed:\n{e}")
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
    # View actions
    # -------------------------
    def zoom_full_extent(self):
        if not self.zoom_widget:
            return
        z = self.zoom_widget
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

        # center of visible canvas area (in canvas coords)
        cx = canvas.canvasx(cw / 2.0)
        cy = canvas.canvasy(ch / 2.0)

        # single zoom system: scale, then center container on canvas center
        canvas.scale('all', cx, cy, factor, factor)
        z.imscale = target_imscale

        # update pyramid bookkeeping
        k = z.imscale * z._ZoomPanCanvas__ratio
        z._ZoomPanCanvas__curr_img = min((-1) * int(math.log(k, z._ZoomPanCanvas__reduction)),
                                         len(z._ZoomPanCanvas__pyramid) - 1)
        z._ZoomPanCanvas__scale = k * math.pow(z._ZoomPanCanvas__reduction,
                                               max(0, z._ZoomPanCanvas__curr_img))

        # center the image rectangle so its center aligns to canvas center
        disp_w = z.imwidth * z.imscale
        disp_h = z.imheight * z.imscale
        x0 = cx - disp_w / 2.0
        y0 = cy - disp_h / 2.0
        canvas.coords(z.container, x0, y0, x0 + disp_w, y0 + disp_h)

        z._ZoomPanCanvas__show_image()
        z._update_status_label()
        self.update_thumbnail_viewport()

    def zoom_1_1(self):
        if self.zoom_widget:
            self.zoom_widget._reset_zoom()

    def zoom_in(self):
        if self.zoom_widget:
            self.zoom_widget.zoom_at_canvas_center(1.1)
            self.zoom_widget._update_status_label()

    def zoom_out(self):
        if self.zoom_widget:
            self.zoom_widget.zoom_at_canvas_center(0.9)
            self.zoom_widget._update_status_label()

    # -------------------------
    # Georeference actions
    # -------------------------
    def set_scale(self):
        result = simpledialog.askstring("Set Scale", "Enter scale (integer) [blank to clear]:")
        if result is not None:
            if result.strip() == "":
                self.scale_value = None
                self.update_info_label()
            else:
                try:
                    self.scale_value = int(result)
                    if self.scale_value < 1:
                        raise ValueError
                    self.update_info_label()
                except ValueError:
                    messagebox.showerror("Invalid input", "Scale must be a positive integer.")
                    self.set_scale()

    def set_projection(self):
        result = simpledialog.askstring("Set Projection", "Enter WKID (EPSG) for projection [blank to clear]:")
        if result is not None:
            if result.strip() == "":
                self.projection_value = None
                self.projection_units = None
            else:
                crs_name, crs_unit = epsg_pyproj(result.strip())
                self.projection_value = crs_name
                self.projection_units = crs_unit
        self.update_info_label()

    def update_info_label(self):
        info_text = ""
        if getattr(self, "scale_value", None) is not None:
            info_text += f"Scale: {self.scale_value}  "
        if getattr(self, "projection_value", None) is not None:
            info_text += f"Projection: {self.projection_value} ({self.projection_units})"
        info_text += f" | Ref Points: {len(self.ref_points)} | BBox Points: {len(self.bounding_box_points)}"
        self.info_label.config(text=info_text)

    def _on_left_click(self, event):
        if not self.zoom_widget:
            return
        mode = getattr(self, "_click_mode", None)
        if mode == "reference_point":
            self.add_reference_point(event)
        elif mode == "bounding_box":
            self.add_bounding_box_point(event)
        else:
            self.config(cursor='arrow')
            px, py = self.zoom_widget.canvas_to_image_coords(event.x, event.y)
            messagebox.showinfo("Image Coordinate", f"Pixel: ({px}, {py})")

    def define_reference_point(self):
        if not self.zoom_widget:
            messagebox.showerror("Error", "Open an image first.")
            return
        messagebox.showinfo("Reference Point", "Left-click on the image to add a reference point.")
        self._click_mode = "reference_point"
        self.config(cursor='crosshair')

    def add_reference_point(self, event):
        pixel_x, pixel_y = self.zoom_widget.canvas_to_image_coords(event.x, event.y)
        coord_str = simpledialog.askstring("Map Coordinates", "Enter map coordinates as 'x,y':")
        if coord_str:
            try:
                map_x, map_y = map(float, coord_str.split(","))
                self.ref_points.append((pixel_x, pixel_y, map_x, map_y))
                messagebox.showinfo(
                    "Reference Points",
                    f"Reference point added:\nPixel ({pixel_x}, {pixel_y}) -> Map ({map_x}, {map_y})"
                )
            except Exception:
                messagebox.showerror("Error", "Invalid map coordinates. Use the format x,y")
        self._click_mode = None
        self.config(cursor='arrow')
        self.update_info_label()

    def define_bounding_box(self):
        if len(self.ref_points) < 3:
            messagebox.showerror("Error", "At least 3 reference points are required to define a bounding box.")
            return
        messagebox.showinfo("Bounding Box", "Left-click to add 3 points to define the bounding box.")
        self.bounding_box_points = []
        self._click_mode = "bounding_box"
        self.config(cursor='crosshair')

    def add_bounding_box_point(self, event):
        pixel_x, pixel_y = self.zoom_widget.canvas_to_image_coords(event.x, event.y)
        self.bounding_box_points.append((pixel_x, pixel_y))
        count = len(self.bounding_box_points)
        messagebox.showinfo("Bounding Box", f"Bounding box point {count} added at pixel ({pixel_x}, {pixel_y}).")
        if count == 3:
            self._click_mode = None
            self.config(cursor='arrow')
            self.bounding_box_map_coords = [(px, py) for px, py in self.bounding_box_points]
            messagebox.showinfo("Bounding Box", "Bounding box set (dummy conversion).")
            self.update_info_label()

    def save_georef_info(self):
        if not self.ref_points:
            messagebox.showerror("Error", "No reference points defined.")
            return
        filename = filedialog.asksaveasfilename(
            title="Save Georeferencing Info",
            defaultextension=".txt",
            filetypes=[("Text Files", "*.txt")]
        )
        if filename:
            try:
                with open(filename, "w") as f:
                    f.write("SourceX\tSourceY\tMapX\tMapY\n")
                    for ref in self.ref_points:
                        f.write(f"{ref[0]}\t{ref[1]}\t{ref[2]}\t{ref[3]}\n")
                    if hasattr(self, "bounding_box_map_coords"):
                        f.write("\nBounding Box Points:\n")
                        for pt in self.bounding_box_map_coords:
                            f.write(f"{pt[0]}\t{pt[1]}\n")
                messagebox.showinfo("Save", "Georeferencing info saved successfully.")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save file: {e}")


if __name__ == "__main__":
    app = GeoRefApp()
    app.mainloop()
