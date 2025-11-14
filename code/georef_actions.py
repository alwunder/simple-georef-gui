"""Action callbacks for the Simple Georef GUI."""

import importlib
import math
import os
import tempfile
import threading
from tkinter import filedialog, messagebox, simpledialog

from PIL import Image

from .georef_canvas import ZoomPanCanvas
from .georef_crs import epsg_pyproj

_fitz_spec = importlib.util.find_spec("fitz")
fitz = importlib.import_module("fitz") if _fitz_spec else None


class GeoRefActions:
    """Encapsulate command callbacks operating on a :class:`GeoRefApp`."""

    def __init__(self, controller):
        self.controller = controller
        self._open_file_active = False

    @property
    def callbacks(self):
        controller = self.controller
        return {
            "open_file": self.open_file,
            "zoom_full_extent": self.zoom_full_extent,
            "zoom_1_1": self.zoom_1_1,
            "zoom_in": self.zoom_in,
            "zoom_out": self.zoom_out,
            "define_reference_point": self.define_reference_point,
            "define_bounding_box": self.define_bounding_box,
            "set_scale": self.set_scale,
            "set_projection": self.set_projection,
            "save_georef_info": self.save_georef_info,
            "toggle_center_crosshair": self.toggle_center_crosshair,
            "exit": controller.quit,
        }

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
            if fitz is None:
                raise RuntimeError("PDF support requires the PyMuPDF (fitz) library.")
            new_temp_image = self._convert_pdf_to_png(file_path)
            filename = new_temp_image
        return {
            "display_name": display_name,
            "filename": filename,
            "new_temp_image": new_temp_image,
        }

    def _convert_pdf_to_png(self, file_path):
        with fitz.open(file_path) as pdf_doc:
            if pdf_doc.page_count == 0:
                raise ValueError("PDF has no pages")
            page = pdf_doc[0]
            zoom_matrix = fitz.Matrix(2.0, 2.0)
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
                controller.update_window_title()
                controller.generate_thumbnail(filename)
                zoom_widget.set_left_click_handler(self.on_left_click)
                zoom_widget.set_status_label(controller.status_label)
                zoom_widget.set_crosshair_leg_length(controller.center_crosshair_leg_length)
                zoom_widget.set_crosshair_enabled(controller.center_crosshair_var.get())
                controller.status_label.config(text="Open an image to begin georeferencing", font=("TkDefaultFont", 9))
                controller.update_info_label()
                controller.after(100, self.zoom_full_extent)
                controller._temp_pdf_image = new_temp_image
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

    def zoom_1_1(self):
        controller = self.controller
        if controller.zoom_widget:
            controller.zoom_widget._reset_zoom()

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

    def toggle_center_crosshair(self):
        controller = self.controller
        if not controller.zoom_widget:
            return
        controller.zoom_widget.set_crosshair_leg_length(controller.center_crosshair_leg_length)
        controller.zoom_widget.set_crosshair_enabled(controller.center_crosshair_var.get())

    def set_scale(self):
        controller = self.controller
        result = simpledialog.askstring("Set Scale", "Enter scale (integer) [blank to clear]:")
        if result is not None:
            if result.strip() == "":
                controller.scale_value = None
            else:
                try:
                    controller.scale_value = int(result)
                    if controller.scale_value < 1:
                        raise ValueError
                except ValueError:
                    messagebox.showerror("Invalid input", "Scale must be a positive integer.")
                    self.set_scale()
                    return
        controller.update_info_label()

    def set_projection(self):
        controller = self.controller
        result = simpledialog.askstring("Set Projection", "Enter WKID (EPSG) for projection [blank to clear]:")
        if result is not None:
            if result.strip() == "":
                controller.projection_value = None
                controller.projection_units = None
            else:
                crs_name, crs_unit = epsg_pyproj(result.strip())
                controller.projection_value = crs_name
                controller.projection_units = crs_unit
        controller.update_info_label()

    def on_left_click(self, event):
        controller = self.controller
        if not controller.zoom_widget:
            return
        mode = getattr(controller, "_click_mode", None)
        if mode == "reference_point":
            self.add_reference_point(event)
        elif mode == "bounding_box":
            self.add_bounding_box_point(event)
        else:
            controller.config(cursor='arrow')
            px, py = controller.zoom_widget.canvas_to_image_coords(event.x, event.y)
            messagebox.showinfo("Image Coordinate", f"Pixel: ({px}, {py})")

    def define_reference_point(self):
        controller = self.controller
        if not controller.zoom_widget:
            messagebox.showerror("Error", "Open an image first.")
            return
        messagebox.showinfo("Reference Point", "Left-click on the image to add a reference point.")
        controller._click_mode = "reference_point"
        controller.config(cursor='crosshair')

    def add_reference_point(self, event):
        controller = self.controller
        pixel_x, pixel_y = controller.zoom_widget.canvas_to_image_coords(event.x, event.y)
        coord_str = simpledialog.askstring("Map Coordinates", "Enter map coordinates as 'x,y':")
        if coord_str:
            try:
                map_x, map_y = map(float, coord_str.split(","))
                controller.ref_points.append((pixel_x, pixel_y, map_x, map_y))
                messagebox.showinfo(
                    "Reference Points",
                    f"Reference point added:\nPixel ({pixel_x}, {pixel_y}) -> Map ({map_x}, {map_y})"
                )
            except Exception:
                messagebox.showerror("Error", "Invalid map coordinates. Use the format x,y")
        controller._click_mode = None
        controller.config(cursor='arrow')
        controller.update_info_label()

    def define_bounding_box(self):
        controller = self.controller
        if len(controller.ref_points) < 3:
            messagebox.showerror("Error", "At least 3 reference points are required to define a bounding box.")
            return
        messagebox.showinfo("Bounding Box", "Left-click to add 3 points to define the bounding box.")
        controller.bounding_box_points = []
        controller._click_mode = "bounding_box"
        controller.config(cursor='crosshair')

    def add_bounding_box_point(self, event):
        controller = self.controller
        pixel_x, pixel_y = controller.zoom_widget.canvas_to_image_coords(event.x, event.y)
        controller.bounding_box_points.append((pixel_x, pixel_y))
        count = len(controller.bounding_box_points)
        messagebox.showinfo("Bounding Box", f"Bounding box point {count} added at pixel ({pixel_x}, {pixel_y}).")
        if count == 3:
            controller._click_mode = None
            controller.config(cursor='arrow')
            controller.bounding_box_map_coords = [(px, py) for px, py in controller.bounding_box_points]
            messagebox.showinfo("Bounding Box", "Bounding box set (dummy conversion).")
            controller.update_info_label()

    def save_georef_info(self):
        controller = self.controller
        if not controller.ref_points:
            messagebox.showerror("Error", "No reference points defined.")
            return
        filename = filedialog.asksaveasfilename(
            title="Save Georeferencing Info",
            defaultextension=".txt",
            filetypes=[("Text Files", "*.txt")]
        )
        if filename:
            try:
                with open(filename, "w", encoding="utf-8") as outfile:
                    outfile.write("SourceX\tSourceY\tMapX\tMapY\n")
                    for ref in controller.ref_points:
                        outfile.write(f"{ref[0]}\t{ref[1]}\t{ref[2]}\t{ref[3]}\n")
                    if hasattr(controller, "bounding_box_map_coords"):
                        outfile.write("\nBounding Box Points:\n")
                        for pt in controller.bounding_box_map_coords:
                            outfile.write(f"{pt[0]}\t{pt[1]}\n")
                messagebox.showinfo("Save", "Georeferencing info saved successfully.")
            except Exception as exc:
                messagebox.showerror("Error", f"Failed to save file: {exc}")
