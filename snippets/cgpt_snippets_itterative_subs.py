"""
merged_georef_with_zoompan.py

Merged GeoRefApp (tkinter) + ZoomPanCanvas (advanced zoom/pan from provided script).
- ZoomPanCanvas is a reusable class wrapping your original CanvasImage code (kept logic).
- GeoRefApp now uses ZoomPanCanvas for image display/navigation.
- UPDATED: ttk usage for frames/labels, consistent grid layout.
- UPDATED: canvas_to_image_coords integrated and accounts for zoom/pan/anchor/scroll.
"""

import math
import warnings
import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox
from tkinter import ttk  # UPDATED: use ttk themed widgets
from PIL import Image, ImageTk
import subprocess
import os

# ---------------------------
# AutoScrollbar (unchanged logic, small adaptation)
# ---------------------------
class AutoScrollbar(ttk.Scrollbar):
    """ A scrollbar that hides itself if it's not needed. Works only for grid geometry manager """
    def set(self, lo, hi):
        if float(lo) <= 0.0 and float(hi) >= 1.0:
            self.grid_remove()
        else:
            self.grid()
            ttk.Scrollbar.set(self, lo, hi)

    def pack(self, **kw):
        raise tk.TclError('Cannot use pack with the widget ' + self.__class__.__name__)

    def place(self, **kw):
        raise tk.TclError('Cannot use place with the widget ' + self.__class__.__name__)

# ---------------------------
# ZoomPanCanvas (adapted from your CanvasImage)
# ---------------------------
class ZoomPanCanvas:
    """
    Reusable zoom/pan canvas adapted from your advanced CanvasImage script.
    Usage:
        z = ZoomPanCanvas(parent, path)
        z.grid(row=0, column=0, sticky="nsew")
        # access the tk.Canvas with z.canvas
        # convert canvas event coords to original image pixels:
        px, py = z.canvas_to_image_coords(event.x, event.y)
    """
    def __init__(self, placeholder, path):
        # PUBLIC
        self.imscale = 1.0   # scale for the canvas image zoom, public
        self.path = path     # image path (public)
        # CONFIG (kept from original)
        self.__delta = 1.3
        self.__filter = Image.LANCZOS
        self.__previous_state = 0
        self.__huge = False
        self.__huge_size = 14000
        self.__band_width = 1024

        # Create frame container
        self.__imframe = ttk.Frame(placeholder)  # UPDATED: use ttk.Frame
        # Scrollbars
        hbar = AutoScrollbar(self.__imframe, orient='horizontal')
        vbar = AutoScrollbar(self.__imframe, orient='vertical')
        hbar.grid(row=1, column=0, sticky='we')
        vbar.grid(row=0, column=1, sticky='ns')

        # Canvas (public)
        self.canvas = tk.Canvas(self.__imframe, highlightthickness=0,
                                xscrollcommand=hbar.set, yscrollcommand=vbar.set, bg='gray')
        self.canvas.grid(row=0, column=0, sticky='nswe')
        self.__imframe.rowconfigure(0, weight=1)
        self.__imframe.columnconfigure(0, weight=1)

        hbar.configure(command=self.__scroll_x)
        vbar.configure(command=self.__scroll_y)
        
        #USE THIS
        # Bind events (the canvas handles wheel, drag, keyboard)
        # --- Bind events (modified: middle = pan, wheel = zoom, left reserved for GeoRef) ---
        self.canvas.bind('<Configure>', lambda event: self.__show_image())

        # Middle mouse button press + drag = pan
        self.canvas.bind('<ButtonPress-2>', self.__move_from)
        self.canvas.bind('<B2-Motion>',     self.__move_to)
        self.canvas.bind('<ButtonRelease-2>', lambda e: self.canvas.config(cursor=''))  # optional cursor reset

        # Mouse wheel = zoom (Windows/macOS)
        self.canvas.bind('<MouseWheel>', self.__wheel)
        # Linux scroll events
        self.canvas.bind('<Button-5>',   self.__wheel)
        self.canvas.bind('<Button-4>',   self.__wheel)
        
        # --- Optional: disable right-click pan, or assign a menu ---
        self.canvas.bind('<ButtonPress-3>', self.show_context_menu)  # optional
        
        # Key bindings (unchanged)
        self.canvas.bind('<Key>', lambda event: self.canvas.after_idle(self.__keystroke, event))


        #OLD
        # --- Zoom ---
        self.canvas.bind('<MouseWheel>', self.zoom)  # Zoom in/out with scroll wheel

        # --- Pan (middle mouse button) ---
        self.canvas.bind('<ButtonPress-2>', self.pan_start)
        self.canvas.bind('<B2-Motion>', self.pan_move)


        #OLD
        # Bind events (same as original; the canvas handles wheel, drag, keyboard)
        self.canvas.bind('<Configure>', lambda event: self.__show_image())
        self.canvas.bind('<ButtonPress-1>', self.__move_from)
        self.canvas.bind('<B1-Motion>',     self.__move_to)
        self.canvas.bind('<MouseWheel>', self.__wheel)
        self.canvas.bind('<Button-5>',   self.__wheel)
        self.canvas.bind('<Button-4>',   self.__wheel)
        self.canvas.bind('<Key>', lambda event: self.canvas.after_idle(self.__keystroke, event))

        # Load image (suppress DecompressionBombWarning if needed)
        Image.MAX_IMAGE_PIXELS = 1000000000
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            self.__image = Image.open(self.path)
        self.imwidth, self.imheight = self.__image.size

        # huge image handling (kept original logic)
        if self.imwidth * self.imheight > self.__huge_size * self.__huge_size and \
           getattr(self.__image, "tile", None) and self.__image.tile[0][0] == 'raw':
            self.__huge = True
            self.__offset = self.__image.tile[0][2]
            self.__tile = [self.__image.tile[0][0],
                           [0, 0, self.imwidth, 0],
                           self.__offset,
                           self.__image.tile[0][3]]

        self.__min_side = min(self.imwidth, self.imheight)
        self.__pyramid = [self.smaller()] if self.__huge else [Image.open(self.path)]
        self.__ratio = max(self.imwidth, self.imheight) / self.__huge_size if self.__huge else 1.0
        self.__curr_img = 0
        self.__scale = self.imscale * self.__ratio
        self.__reduction = 2

        # build pyramid like original
        w, h = self.__pyramid[-1].size
        while w > 512 and h > 512:
            w /= self.__reduction
            h /= self.__reduction
            self.__pyramid.append(self.__pyramid[-1].resize((int(w), int(h)), self.__filter))

        # Create container rectangle representing the image bounds in canvas coords
        self.container = self.canvas.create_rectangle((0, 0, self.imwidth, self.imheight), width=0)
        self.__show_image()
        self.canvas.focus_set()

    # same methods "smaller", "grid", "destroy", scrolling, drawing, move, wheel, keystroke, crop
    # I'll include the essential methods below (kept as close to original logic as possible)
    def smaller(self):
        w1, h1 = float(self.imwidth), float(self.imheight)
        w2, h2 = float(self.__huge_size), float(self.__huge_size)
        aspect_ratio1 = w1 / h1
        aspect_ratio2 = w2 / h2
        if aspect_ratio1 == aspect_ratio2:
            image = Image.new('RGB', (int(w2), int(h2)))
            k = h2 / h1
            w = int(w2)
        elif aspect_ratio1 > aspect_ratio2:
            image = Image.new('RGB', (int(w2), int(w2 / aspect_ratio1)))
            k = h2 / w1
            w = int(w2)
        else:
            image = Image.new('RGB', (int(h2 * aspect_ratio1), int(h2)))
            k = h2 / h1
            w = int(h2 * aspect_ratio1)
        i, j, n = 0, 1, round(0.5 + self.imheight / self.__band_width)
        while i < self.imheight:
            band = min(self.__band_width, self.imheight - i)
            self.__tile[1][3] = band
            self.__tile[2] = self.__offset + self.imwidth * i * 3
            self.__image.close()
            self.__image = Image.open(self.path)
            self.__image.size = (self.imwidth, band)
            self.__image.tile = [self.__tile]
            cropped = self.__image.crop((0, 0, self.imwidth, band))
            image.paste(cropped.resize((w, int(band * k)+1), self.__filter), (0, int(i * k)))
            i += band
            j += 1
        return image

    def grid(self, **kw):
        """Place the ZoomPanCanvas frame into parent grid."""
        self.__imframe.grid(**kw)
        self.__imframe.grid(sticky='nswe')

    def destroy(self):
        """Clean up resources."""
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

    def __scroll_x(self, *args, **kwargs):
        self.canvas.xview(*args)
        self.__show_image()

    def __scroll_y(self, *args, **kwargs):
        self.canvas.yview(*args)
        self.__show_image()

    def __show_image(self):
        box_image = self.canvas.coords(self.container)
        box_canvas = (self.canvas.canvasx(0),
                      self.canvas.canvasy(0),
                      self.canvas.canvasx(self.canvas.winfo_width()),
                      self.canvas.canvasy(self.canvas.winfo_height()))
        box_img_int = tuple(map(int, box_image))
        box_scroll = [min(box_img_int[0], box_canvas[0]), min(box_img_int[1], box_canvas[1]),
                      max(box_img_int[2], box_canvas[2]), max(box_img_int[3], box_canvas[3])]
        if  box_scroll[0] == box_canvas[0] and box_scroll[2] == box_canvas[2]:
            box_scroll[0]  = box_img_int[0]
            box_scroll[2]  = box_img_int[2]
        if  box_scroll[1] == box_canvas[1] and box_scroll[3] == box_canvas[3]:
            box_scroll[1]  = box_img_int[1]
            box_scroll[3]  = box_img_int[3]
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
                     int(x2 / self.__scale), int(y2 / self.__scale)))
            imagetk = ImageTk.PhotoImage(image.resize((int(x2 - x1), int(y2 - y1)), self.__filter))
            imageid = self.canvas.create_image(max(box_canvas[0], box_img_int[0]),
                                               max(box_canvas[1], box_img_int[1]),
                                               anchor='nw', image=imagetk)
            self.canvas.lower(imageid)
            # keep reference to avoid GC
            self.canvas.imagetk = imagetk
    
    #NEW
    def __move_from(self, event):
        self.canvas.scan_mark(event.x, event.y)
        self.canvas.config(cursor='fleur')

    def __move_to(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        self.__show_image()
    
    #OLD
    def __move_from(self, event):
        self.canvas.scan_mark(event.x, event.y)

    def __move_to(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        self.__show_image()

    def outside(self, x, y):
        bbox = self.canvas.coords(self.container)
        if bbox[0] < x < bbox[2] and bbox[1] < y < bbox[3]:
            return False
        else:
            return True

    def __wheel(self, event):
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        if self.outside(x, y): return
        scale = 1.0
        # Linux / Windows differences
        if getattr(event, "num", None) == 5 or getattr(event, "delta", 0) == -120:
            if round(self.__min_side * self.imscale) < 30: return
            self.imscale /= self.__delta
            scale        /= self.__delta
        if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) == 120:
            i = min(self.canvas.winfo_width(), self.canvas.winfo_height()) >> 1
            if i < self.imscale: return
            self.imscale *= self.__delta
            scale        *= self.__delta
        k = self.imscale * self.__ratio
        self.__curr_img = min((-1) * int(math.log(k, self.__reduction)), len(self.__pyramid) - 1)
        self.__scale = k * math.pow(self.__reduction, max(0, self.__curr_img))
        self.canvas.scale('all', x, y, scale, scale)
        self.__show_image()

    def __keystroke(self, event):
        if event.state - self.__previous_state == 4:
            pass
        else:
            self.__previous_state = event.state
            if event.keycode in [68, 39, 102]:
                self.__scroll_x('scroll',  1, 'unit', event=event)
            elif event.keycode in [65, 37, 100]:
                self.__scroll_x('scroll', -1, 'unit', event=event)
            elif event.keycode in [87, 38, 104]:
                self.__scroll_y('scroll', -1, 'unit', event=event)
            elif event.keycode in [83, 40, 98]:
                self.__scroll_y('scroll',  1, 'unit', event=event)

    def crop(self, bbox):
        if self.__huge:
            band = bbox[3] - bbox[1]
            self.__tile[1][3] = band
            self.__tile[2] = self.__offset + self.imwidth * bbox[1] * 3
            self.__image.close()
            self.__image = Image.open(self.path)
            self.__image.size = (self.imwidth, band)
            self.__image.tile = [self.__tile]
            return self.__image.crop((bbox[0], 0, bbox[2], band))
        else:
            return self.__pyramid[0].crop(bbox)

    # ------------------------
    # NEW: robust canvas->image an image->canvas coordinate conversion
    # ------------------------
    def canvas_to_image_coords(self, event_x, event_y):
        """
        Convert canvas event coordinates (event.x, event.y) to
        coordinates in the ORIGINAL image pixel space, accounting for:
          - current imscale (zoom)
          - canvas scroll/translation
          - container rectangle anchor/position
        Returns (img_x, img_y) integers clamped inside [0..width-1],[0..height-1]
        """
        # Convert widget coords -> canvas coords (account scroll)
        cx = self.canvas.canvasx(event_x)
        cy = self.canvas.canvasy(event_y)

        # Container box is [x0,y0,x1,y1] in canvas coordinates (this corresponds to drawn image bounds)
        box_image = self.canvas.coords(self.container)  # [x0,y0,x1,y1]

        # Top-left corner of the image in canvas coords
        img_canvas_x0 = box_image[0]
        img_canvas_y0 = box_image[1]

        # Convert canvas coords to image coords: subtract top-left, divide by scale
        # Use self.imscale as the current displayed pixel scale: pixel_on_canvas = img_px * imscale + img_canvas_x0
        # Therefore: img_px = (canvas_coord - img_canvas_x0) / imscale
        if self.imscale == 0:
            return 0, 0
        img_x = (cx - img_canvas_x0) / self.imscale
        img_y = (cy - img_canvas_y0) / self.imscale

        # Clamp to image bounds
        img_x = max(0, min(self.imwidth - 1, int(round(img_x))))
        img_y = max(0, min(self.imheight - 1, int(round(img_y))))
        return img_x, img_y
    
    #OLD    
    def canvas_to_image_coords(self, event_x, event_y):
        """
        Convert canvas (widget) coords to original image pixel coords,
        accounting for:
          - current imscale
          - container position
          - all prior canvas.scale transformations
        """
        # 1. Canvas coordinates accounting for scroll
        cx = self.canvas.canvasx(event_x)
        cy = self.canvas.canvasy(event_y)

        # 2. Container rectangle coordinates (top-left corner)
        box = self.canvas.coords(self.container)
        # box = [x0, y0, x1, y1] in canvas space, already scaled

        # 3. Current displayed width and height of the image on canvas
        disp_width = box[2] - box[0]
        disp_height = box[3] - box[1]

        # 4. Map canvas coords -> original image coords
        img_x = (cx - box[0]) * self.imwidth / disp_width
        img_y = (cy - box[1]) * self.imheight / disp_height

        # 5. Clamp to image bounds
        img_x = max(0, min(self.imwidth - 1, int(round(img_x))))
        img_y = max(0, min(self.imheight - 1, int(round(img_y))))
        return img_x, img_y

    def image_to_canvas_coords(self, img_x, img_y):
        """
        Convert image coordinates to canvas coordinates
        """
        x0, y0 = self.canvas.coords(self.container)[:2]  # image top-left on canvas
        canvas_x = x0 + img_x * self.imscale
        canvas_y = y0 + img_y * self.imscale
        return canvas_x, canvas_y

    def image_to_canvas_coords(self, img_x, img_y):
        box = self.canvas.coords(self.container)
        disp_width = box[2] - box[0]
        disp_height = box[3] - box[1]

        cx = box[0] + img_x * disp_width / self.imwidth
        cy = box[1] + img_y * disp_height / self.imheight
        return cx, cy


    # ------------------------
    # Convenience zoom helpers used by GeoRefApp menu actions
    # ------------------------
    # NEW: Centered zoom helper function
    def zoom_at_canvas_center(self, factor):
        """
        Zoom the canvas around the center of the visible area.
        Works exactly like the mouse wheel zoom.
        """
        # --- Get canvas center in canvas coordinates ---
        cx = self.canvas.canvasx(self.canvas.winfo_width() / 2)
        cy = self.canvas.canvasy(self.canvas.winfo_height() / 2)

        # --- Update logical image scale ---
        self.imscale *= factor

        # --- Compute pyramid level etc. as in wheel zoom ---
        k = self.imscale * self.__ratio
        self.__curr_img = min((-1) * int(math.log(k, self.__reduction)), len(self.__pyramid) - 1)
        self.__scale = k * math.pow(self.__reduction, max(0, self.__curr_img))

        # --- Scale all canvas items around center ---
        self.canvas.scale('all', cx, cy, factor, factor)

        # --- Redraw image for current visible region ---
        self.__show_image()
    
    #OLD    
    def zoom_at_canvas_center(self, factor):
        """
        Zoom the given ZoomPanCanvas around the center of the visible canvas area.
        self: instance of ZoomPanCanvas
        factor: >1 to zoom in, <1 to zoom out
        """
        # --- Get canvas center in canvas coordinates ---
        cx = self.canvas.canvasx(self.canvas.winfo_width() / 2)
        cy = self.canvas.canvasy(self.canvas.winfo_height() / 2)

        # --- Convert canvas coords to image coords ---
        img_x, img_y = self.canvas_to_image_coords(cx, cy)

        # --- Apply the zoom factor ---
        self.imscale *= factor

        # --- Re-center so the same image point stays under canvas center ---
        new_cx, new_cy = self.image_to_canvas_coords(img_x, img_y)
        dx = new_cx - cx
        dy = new_cy - cy
        self.canvas.move(self.container, -dx, -dy)
        self.__show_image()  # UPDATED: redraw using internal method        

# ---------------------------
# Main Application
# ---------------------------
class GeoRefApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Georeference Application")
        self.geometry("1024x768")

        # App state
        self.current_image_path = None
        self.zoom_widget = None  # ZoomPanCanvas instance
        self.ref_points = []     # (pixel_x, pixel_y, map_x, map_y)
        self.bounding_box_points = []

        # UI
        self.create_menus()
        self.create_widgets()

        # click mode (None / "reference_point" / "bounding_box")
        self._click_mode = None

    def create_menus(self):
        menubar = tk.Menu(self)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open", command=self.open_file)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.quit)
        menubar.add_cascade(label="File", menu=file_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="Zoom to full extent", command=self.zoom_full_extent)
        view_menu.add_command(label="Zoom 1:1 resolution", command=self.zoom_1_1)
        view_menu.add_command(label="Zoom in", command=self.zoom_in)
        view_menu.add_command(label="Zoom out", command=self.zoom_out)
        menubar.add_cascade(label="View", menu=view_menu)

        georef_menu = tk.Menu(menubar, tearoff=0)
        georef_menu.add_command(label="Set scale", command=self.set_scale)
        georef_menu.add_command(label="Set Projection", command=self.set_projection)
        georef_menu.add_command(label="Set reference points", command=self.set_reference_points)
        georef_menu.add_command(label="Set bounding box", command=self.set_bounding_box)
        georef_menu.add_command(label="Save georeferencing info", command=self.save_georef_info)
        menubar.add_cascade(label="Georeference", menu=georef_menu)

        self.config(menu=menubar)

    def create_widgets(self):
        # Main frame to host the ZoomPanCanvas
        self.main_frame = ttk.Frame(self)  # UPDATED: use ttk
        self.main_frame.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.main_frame.rowconfigure(0, weight=1)
        self.main_frame.columnconfigure(0, weight=1)

        # Thumbnail on the right
        self.thumbnail_frame = ttk.Frame(self, width=260)  # UPDATED: use ttk
        self.thumbnail_frame.grid(row=0, column=1, sticky="ns")
        self.thumbnail_label = ttk.Label(self.thumbnail_frame, text="Thumbnail will appear here")
        self.thumbnail_label.pack(padx=5, pady=5)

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

        # Create ZoomPanCanvas with provided filename (uses the exact code you provided)
        try:
            self.zoom_widget = ZoomPanCanvas(self.main_frame, filename)
            self.zoom_widget.grid(row=0, column=0, sticky="nsew")
            self.current_image_path = filename
            # Generate thumbnail
            self.generate_thumbnail(filename)
            # Bind right-click to a single central handler for adding reference/bbox points
            # (left-click is used by zoom_widget for panning)
            self.zoom_widget.canvas.bind("<Button-3>", self._on_right_click)
            self.update_info_label()
        except Exception as e:
            messagebox.showerror("Error", f"Cannot open image:\r\n{e}")
            return

    def generate_thumbnail(self, image_path_or_pil):
        try:
            if isinstance(image_path_or_pil, str):
                img = Image.open(image_path_or_pil)
            else:
                img = image_path_or_pil
            thumb = img.copy()
            thumb.thumbnail((240, 240))
            self.thumbnail_photo = ImageTk.PhotoImage(thumb)
            self.thumbnail_label.config(image=self.thumbnail_photo, text="")
        except Exception as e:
            self.thumbnail_label.config(text=f"Thumbnail failed:\n{e}")

    # -------------------------
    # View actions (call ZoomPanCanvas helpers)
    # -------------------------
    # UPDATED: center-anchored zoom commands
    def zoom_full_extent(self):
        if self.zoom_widget:
            z = self.zoom_widget
            canvas = z.canvas

            # Ensure sizes are up-to-date
            canvas.update_idletasks()

            # Visible canvas viewport size (widget size)
            canvas_w = canvas.winfo_width()
            canvas_h = canvas.winfo_height()
            if canvas_w <= 1 or canvas_h <= 1:
                return

            # Desired scale to fit the entire image in the viewport
            desired_imscale = min(canvas_w / float(z.imwidth), canvas_h / float(z.imheight))

            # Avoid zero / extremely small
            if desired_imscale <= 0:
                return

            # Compute multiplicative factor relative to current logical imscale
            factor = desired_imscale / float(z.imscale)
            # If factor is essentially 1, just center the image without scaling
            do_scale = abs(factor - 1.0) > 1e-6

            # Use canvas center as pivot (behaves like mouse-wheel zoom centered on view)
            cx = canvas.canvasx(canvas_w / 2)
            cy = canvas.canvasy(canvas_h / 2)

            if do_scale:
                # 1) Scale all canvas items so overlays and previous transforms remain consistent
                canvas.scale('all', cx, cy, factor, factor)

                # 2) Update logical imscale and pyramid-related values (match wheel/zoom logic)
                z.imscale *= factor
                k = z.imscale * z._ZoomPanCanvas__ratio
                z._ZoomPanCanvas__curr_img = min((-1) * int(math.log(k, z._ZoomPanCanvas__reduction)),
                                                 len(z._ZoomPanCanvas__pyramid) - 1)
                z._ZoomPanCanvas__scale = k * math.pow(z._ZoomPanCanvas__reduction,
                                                       max(0, z._ZoomPanCanvas__curr_img))

            else:
                # No scaling requested; still update internal values consistently
                z.imscale = desired_imscale
                k = z.imscale * z._ZoomPanCanvas__ratio
                z._ZoomPanCanvas__curr_img = min((-1) * int(math.log(k, z._ZoomPanCanvas__reduction)),
                                                 len(z._ZoomPanCanvas__pyramid) - 1)
                z._ZoomPanCanvas__scale = k * math.pow(z._ZoomPanCanvas__reduction,
                                                       max(0, z._ZoomPanCanvas__curr_img))

            # 3) Compute displayed width/height of image on the canvas (container coords are in canvas coord space)
            disp_w = z.imwidth * z.imscale
            disp_h = z.imheight * z.imscale

            # 4) Compute top-left coords so that image is centered in the *visible* canvas viewport.
            #    canvas.canvasx(0)/canvasy(0) gives the canvas-coordinate of the top-left of the visible area.
            view_x0 = canvas.canvasx(0)
            view_y0 = canvas.canvasy(0)
            x0 = view_x0 + max((canvas_w - disp_w) / 2.0, 0)
            y0 = view_y0 + max((canvas_h - disp_h) / 2.0, 0)

            # 5) Update the container rectangle to the new position and size
            canvas.coords(z.container, x0, y0, x0 + disp_w, y0 + disp_h)

            # 6) Update scrollregion and redraw visible image tile
            z._ZoomPanCanvas__show_image()

    #OLD
    def zoom_full_extent(self):
        if self.zoom_widget:
            canvas = self.zoom_widget.canvas
            # Compute scale factor to fit canvas
            factor = min(canvas.winfo_width() / self.zoom_widget.imwidth,
                         canvas.winfo_height() / self.zoom_widget.imheight) / self.zoom_widget.imscale
            # Apply zoom around canvas center
            self.zoom_widget.zoom_at_canvas_center(factor)

            # --- Center the image in the canvas ---
            canvas.update_idletasks()  # ensure scrollregion is updated
            scrollregion = canvas.bbox(self.zoom_widget.container)  # [x0, y0, x1, y1]

            if scrollregion:
                x0, y0, x1, y1 = scrollregion
                scroll_width = x1 - x0
                scroll_height = y1 - y0

                canvas_width = canvas.winfo_width()
                canvas_height = canvas.winfo_height()

                # compute fraction of scroll to move so image is centered
                x_frac = max((scroll_width - canvas_width) / 2 / scroll_width, 0)
                y_frac = max((scroll_height - canvas_height) / 2 / scroll_height, 0)

                canvas.xview_moveto(x_frac)
                canvas.yview_moveto(y_frac)

    #OLD
    def zoom_full_extent(self):
        if self.zoom_widget:
            canvas = self.zoom_widget.canvas
            # Compute scale factor to fit canvas
            factor = min(canvas.winfo_width() / self.zoom_widget.imwidth,
                         canvas.winfo_height() / self.zoom_widget.imheight) / self.zoom_widget.imscale
            # Apply zoom
            self.zoom_widget.zoom_at_canvas_center(factor)

            # --- Center the image in the canvas ---
            disp_width = self.zoom_widget.imwidth * self.zoom_widget.imscale
            disp_height = self.zoom_widget.imheight * self.zoom_widget.imscale

            canvas_width = canvas.winfo_width()
            canvas_height = canvas.winfo_height()

            # Compute top-left corner to center image
            x0 = max((disp_width - canvas_width) / 2, 0)
            y0 = max((disp_height - canvas_height) / 2, 0)

            # Scroll canvas so that image is centered
            canvas.xview_moveto(x0 / disp_width)
            canvas.yview_moveto(y0 / disp_height)
    #OLD
    def zoom_full_extent(self):
        if self.zoom_widget:
            canvas = self.zoom_widget.canvas
            factor = min(canvas.winfo_width() / self.zoom_widget.imwidth,
                         canvas.winfo_height() / self.zoom_widget.imheight) / self.zoom_widget.imscale
            self.zoom_widget.zoom_at_canvas_center(factor)

    def zoom_1_1(self):
        if self.zoom_widget:
            factor = 1.0 / self.zoom_widget.imscale
            self.zoom_widget.zoom_at_canvas_center(factor)

    def zoom_in(self):
        if self.zoom_widget:
            self.zoom_widget.zoom_at_canvas_center(1.1)

    def zoom_out(self):
        if self.zoom_widget:
            self.zoom_widget.zoom_at_canvas_center(0.9)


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
                self.projection_value = result.strip()
                self.projection_units = "degrees" if self.projection_value == "4326" else "meters"
        self.update_info_label()

    def update_info_label(self):
        info_text = ""
        if getattr(self, "scale_value", None) is not None:
            info_text += f"Scale: {self.scale_value}  "
        if getattr(self, "projection_value", None) is not None:
            info_text += f"Projection: {self.projection_value} ({self.projection_units})"
        info_text += f" | Ref Points: {len(self.ref_points)} | BBox Points: {len(self.bounding_box_points)}"
        self.info_label.config(text=info_text)

    def set_reference_points(self):
        if not self.zoom_widget:
            messagebox.showerror("Error", "Open an image first.")
            return
        messagebox.showinfo("Reference Points", "Right-click on the image to set a reference point. (Right-click chosen so left-click is pan).")
        self._click_mode = "reference_point"

    def _on_right_click(self, event):
        if not self.zoom_widget:
            return
        mode = getattr(self, "_click_mode", None)
        if mode == "reference_point":
            self.add_reference_point(event)
        elif mode == "bounding_box":
            self.add_bounding_box_point(event)
        else:
            px, py = self.zoom_widget.canvas_to_image_coords(event.x, event.y)
            messagebox.showinfo("Image Coordinate", f"Pixel: ({px}, {py})")

    def add_reference_point(self, event):
        # use ZoomPanCanvas coordinate conversion
        pixel_x, pixel_y = self.zoom_widget.canvas_to_image_coords(event.x, event.y)
        coord_str = simpledialog.askstring("Map Coordinates", "Enter map coordinates as 'x,y':")
        if coord_str:
            try:
                map_x, map_y = map(float, coord_str.split(","))
                self.ref_points.append((pixel_x, pixel_y, map_x, map_y))
                messagebox.showinfo("Reference Points",
                                    f"Reference point added:\nPixel ({pixel_x}, {pixel_y}) -> Map ({map_x}, {map_y})")
            except Exception:
                messagebox.showerror("Error", "Invalid map coordinates. Please use the format x,y")
        self._click_mode = None
        self.update_info_label()

    def set_bounding_box(self):
        if len(self.ref_points) < 3:
            messagebox.showerror("Error", "At least 3 reference points are required to set a bounding box.")
            return
        messagebox.showinfo("Bounding Box", "Right-click on the image to set bounding box points (3 points).")
        self.bounding_box_points = []
        self._click_mode = "bounding_box"

    def add_bounding_box_point(self, event):
        pixel_x, pixel_y = self.zoom_widget.canvas_to_image_coords(event.x, event.y)
        self.bounding_box_points.append((pixel_x, pixel_y))
        count = len(self.bounding_box_points)
        messagebox.showinfo("Bounding Box", f"Bounding box point {count} added at pixel ({pixel_x}, {pixel_y}).")
        if count == 3:
            self._click_mode = None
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
