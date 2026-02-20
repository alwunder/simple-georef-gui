"""Canvas and scrollbar widgets for the Simple Georef GUI."""

import math
import warnings
import tkinter as tk
from tkinter import messagebox, ttk
from PIL import Image, ImageColor, ImageTk


DEFAULT_CROSSHAIR_LEG_LENGTH = 80  # display pixels for each arm extending from the center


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
    def __init__(self, placeholder, path, progress_callback=None):
        # PUBLIC
        self.status_label = None
        self.imscale = 1.0
        self.min_imscale = None
        self.max_imscale = 10.0
        self.path = path
        self.crosshair_enabled = False
        self.crosshair_leg_length = DEFAULT_CROSSHAIR_LEG_LENGTH
        self.crosshair_color = '#ff4444'
        self.crosshair_line_width = 1
        self._crosshair_items = ()
        self.display_image_rgba = None
        self.display_image_canvas_origin = (0, 0)
        # CONFIG
        self.__delta = 1.3
        self.__filter = Image.LANCZOS
        self.__previous_state = 0
        self.__huge = False
        self.__huge_size = 14000
        self.__band_width = 1024
        self._progress_callback = progress_callback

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
        self.canvas.grid(row=0, column=0, padx=(2,0), sticky='nswe')
        self.__imframe.rowconfigure(0, weight=1)
        self.__imframe.columnconfigure(0, weight=1)
        hbar.configure(command=self.__scroll_x)
        vbar.configure(command=self.__scroll_y)
        self._pump_progress()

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
        self._pump_progress()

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
        self._pump_progress()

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
        self._pump_progress()

        # Build image pyramid
        w, h = self.__pyramid[-1].size
        while w > 512 and h > 512:
            w /= self.__reduction
            h /= self.__reduction
            self.__pyramid.append(self.__pyramid[-1].resize((int(w), int(h)), self.__filter))
            self._pump_progress()

        # Container rectangle (image bounds in canvas coords)
        self.container = self.canvas.create_rectangle((0, 0, self.imwidth, self.imheight), width=0)
        self.canvas.focus_set()
        self._update_status_label()
        self._pump_progress()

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
            self._pump_progress()
            i += band
        return image

    def _pump_progress(self):
        if callable(self._progress_callback):
            try:
                self._progress_callback()
            except Exception:
                pass

    # --- Frame/grid lifecycle ---
    def grid(self, **kw):
        self.__imframe.grid(**kw)
        self.__imframe.grid(sticky='nswe')

    def destroy(self):
        self._delete_crosshair()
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
            display_x = max(box_canvas[0], box_img_int[0])
            display_y = max(box_canvas[1], box_img_int[1])
            display_width = int(x2 - x1)
            display_height = int(y2 - y1)
            display_image = image.resize((display_width, display_height), self.__filter)
            self.display_image_rgba = display_image.convert('RGBA')
            self.display_image_canvas_origin = (int(round(display_x)), int(round(display_y)))
            imagetk = ImageTk.PhotoImage(display_image)
            imageid = self.canvas.create_image(
                display_x,
                display_y,
                anchor='nw',
                image=imagetk
            )
            self.canvas.lower(imageid)
            self.canvas.imagetk = imagetk  # keep ref
        else:
            self.display_image_rgba = None
            self.display_image_canvas_origin = (0, 0)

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
        aoi = self.canvas.coords(self.container)
        return not (aoi[0] < x < aoi[2] and aoi[1] < y < aoi[3])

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
            img_x0, img_y0, img_x1, img_y1 = viewport
            img_center_x = int(round((img_x0 + img_x1) / 2.0))
            img_center_y = int(round((img_y0 + img_y1) / 2.0))
        else:
            img_center_x = img_center_y = 0
        img_w = int(getattr(self, "imwidth", 0))
        img_h = int(getattr(self, "imheight", 0))
        viewport_w = int(self.canvas.winfo_width())
        viewport_h = int(self.canvas.winfo_height())
        msg = (
            f"Zoom: {zoom_percent:.1f}% | Image: {img_w}×{img_h}"
            f" | Viewport: {viewport_w}×{viewport_h} | Center (img px): "
            f"({img_center_x}, {img_center_y})"
        )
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
        self._refresh_crosshair()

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

    def _delete_crosshair(self):
        if not getattr(self, "canvas", None):
            self._crosshair_items = ()
            return
        for item in self._crosshair_items:
            try:
                self.canvas.delete(item)
            except Exception:
                pass
        self._crosshair_items = ()

    def _refresh_crosshair(self):
        if not getattr(self, "canvas", None):
            return
        if not self.crosshair_enabled:
            self._delete_crosshair()
            return
        if not hasattr(self, "container"):
            self._delete_crosshair()
            return
        if getattr(self, "imwidth", 0) <= 0 or getattr(self, "imheight", 0) <= 0:
            self._delete_crosshair()
            return
        leg_display = max(0.0, float(getattr(self, "crosshair_leg_length", 0)))
        if leg_display <= 0:
            self._delete_crosshair()
            return
        box = self.canvas.coords(self.container)
        if not box:
            self._delete_crosshair()
            return

        disp_w = box[2] - box[0]
        disp_h = box[3] - box[1]
        if disp_w <= 0 or disp_h <= 0:
            self._delete_crosshair()
            return

        viewport = self.get_viewport_image_bounds()
        if not viewport:
            self._delete_crosshair()
            return

        img_x0, img_y0, img_x1, img_y1 = viewport
        center_x = (img_x0 + img_x1) / 2.0
        center_y = (img_y0 + img_y1) / 2.0

        center_x = max(0.0, min(self.imwidth - 1, center_x))
        center_y = max(0.0, min(self.imheight - 1, center_y))

        scale_x = disp_w / float(self.imwidth)
        scale_y = disp_h / float(self.imheight)
        if scale_x <= 0 or scale_y <= 0:
            self._delete_crosshair()
            return

        leg_img_x = leg_display / scale_x
        leg_img_y = leg_display / scale_y

        left_img = max(0.0, center_x - leg_img_x)
        right_img = min(self.imwidth - 1, center_x + leg_img_x)
        top_img = max(0.0, center_y - leg_img_y)
        bottom_img = min(self.imheight - 1, center_y + leg_img_y)

        left_canvas = self.image_to_canvas_coords(left_img, center_y)
        right_canvas = self.image_to_canvas_coords(right_img, center_y)
        top_canvas = self.image_to_canvas_coords(center_x, top_img)
        bottom_canvas = self.image_to_canvas_coords(center_x, bottom_img)

        horizontal_coords = (*left_canvas, *right_canvas)
        vertical_coords = (*top_canvas, *bottom_canvas)

        if (
            len(self._crosshair_items) == 2
            and all(self.canvas.type(item) == 'line' for item in self._crosshair_items)
        ):
            try:
                self.canvas.coords(self._crosshair_items[0], *horizontal_coords)
                self.canvas.coords(self._crosshair_items[1], *vertical_coords)
            except Exception:
                self._delete_crosshair()
                self._create_crosshair(horizontal_coords, vertical_coords)
                return
        else:
            self._delete_crosshair()
            self._create_crosshair(horizontal_coords, vertical_coords)
            return

        for item in self._crosshair_items:
            try:
                self.canvas.itemconfigure(
                    item,
                    fill=self.crosshair_color,
                    width=self.crosshair_line_width,
                )
            except Exception:
                pass
        self.canvas.tag_raise('crosshair')

    def _create_crosshair(self, horizontal_coords, vertical_coords):
        try:
            h_line = self.canvas.create_line(
                *horizontal_coords,
                fill=self.crosshair_color,
                width=self.crosshair_line_width,
                tags=('crosshair',),
            )
            v_line = self.canvas.create_line(
                *vertical_coords,
                fill=self.crosshair_color,
                width=self.crosshair_line_width,
                tags=('crosshair',),
            )
            self._crosshair_items = (h_line, v_line)
            self.canvas.tag_raise('crosshair')
        except Exception:
            self._crosshair_items = ()

    def set_crosshair_enabled(self, enabled):
        self.crosshair_enabled = bool(enabled)
        self._refresh_crosshair()

    def set_crosshair_leg_length(self, length):
        try:
            numeric_length = float(length)
        except (TypeError, ValueError):
            return
        self.crosshair_leg_length = max(0.0, numeric_length)
        self._refresh_crosshair()

    def get_display_background_patch(self, canvas_x, canvas_y, width, height):
        if self.display_image_rgba is None or width <= 0 or height <= 0:
            return None

        origin_x, origin_y = self.display_image_canvas_origin
        display_width, display_height = self.display_image_rgba.size
        patch_left = int(canvas_x)
        patch_top = int(canvas_y)
        patch_right = patch_left + int(width)
        patch_bottom = patch_top + int(height)

        src_left = max(0, patch_left - origin_x)
        src_top = max(0, patch_top - origin_y)
        src_right = min(display_width, patch_right - origin_x)
        src_bottom = min(display_height, patch_bottom - origin_y)

        canvas_bg = self.canvas.cget('bg')
        try:
            bg_rgb = ImageColor.getrgb(canvas_bg)
        except Exception:
            bg_rgb = (128, 128, 128)
        patch_image = Image.new('RGBA', (int(width), int(height)), (*bg_rgb, 255))

        if src_right <= src_left or src_bottom <= src_top:
            return patch_image

        cropped_background = self.display_image_rgba.crop((src_left, src_top, src_right, src_bottom))
        dest_left = src_left - (patch_left - origin_x)
        dest_top = src_top - (patch_top - origin_y)
        patch_image.paste(cropped_background, (dest_left, dest_top))
        return patch_image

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

    # --- Integration helpers for the application controller ---
    def set_left_click_handler(self, handler):
        """Attach or clear the application-provided left-click handler."""
        if handler is None:
            self.canvas.unbind('<Button-1>')
            self._on_left_click = None
            return
        self._on_left_click = handler
        self.canvas.bind('<Button-1>', handler)

    def set_motion_handler(self, handler):
        """Attach or clear a motion handler used while a tool is active."""
        if handler is None:
            self.canvas.unbind('<Motion>')
            self._on_motion = None
            return
        self._on_motion = handler
        self.canvas.bind('<Motion>', handler)

    def set_double_click_handler(self, handler):
        """Attach or clear the double-click handler used by the application."""
        if handler is None:
            self.canvas.unbind('<Double-Button-1>')
            self._on_double_click = None
            return
        self._on_double_click = handler
        self.canvas.bind('<Double-Button-1>', handler)

    def set_status_label(self, label):
        """Provide the status label so zoom/pan updates can reflect in the UI."""
        self.status_label = label
        if self.status_label:
            self._update_status_label()


