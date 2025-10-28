import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox
from PIL import Image, ImageTk
import subprocess
import os


class GeoRefApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Georeference Application")
        self.geometry("1024x768")

        # Store image and georeference parameters
        self.current_image = None
        self.canvas_image = None
        self.zoom_factor = 1.0
        self.scale_value = None
        self.projection_value = None
        self.projection_units = None
        self.ref_points = []  # Each entry: (pixel_x, pixel_y, map_x, map_y)
        self.bounding_box_points = []  # List of (pixel_x, pixel_y)

        # Create UI components
        self.create_menus()
        self.create_widgets()
        self.bind_events()

    def create_menus(self):
        # Create the main menu bar with File, View, and Georeference menus.
        menubar = tk.Menu(self)

        # --- File Menu ---
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open", command=self.open_file)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.quit)
        menubar.add_cascade(label="File", menu=file_menu)

        # --- View Menu ---
        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="Zoom to full extent", command=self.zoom_full_extent)
        view_menu.add_command(label="Zoom 1:1 resolution", command=self.zoom_1_1)
        view_menu.add_command(label="Zoom in", command=self.zoom_in)
        view_menu.add_command(label="Zoom out", command=self.zoom_out)
        menubar.add_cascade(label="View", menu=view_menu)

        # --- Georeference Menu ---
        georef_menu = tk.Menu(menubar, tearoff=0)
        georef_menu.add_command(label="Set scale", command=self.set_scale)
        georef_menu.add_command(label="Set Projection", command=self.set_projection)
        georef_menu.add_command(label="Set reference points", command=self.set_reference_points)
        georef_menu.add_command(label="Set bounding box", command=self.set_bounding_box)
        georef_menu.add_command(label="Save georeferencing info", command=self.save_georef_info)
        menubar.add_cascade(label="Georeference", menu=georef_menu)

        self.config(menu=menubar)

    def create_widgets(self):
        # --- Main Image Canvas ---
        self.canvas = tk.Canvas(self, bg="gray")
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        # --- Thumbnail Frame ---
        self.thumbnail_frame = tk.Frame(self, width=240)
        self.thumbnail_frame.grid(row=0, column=1, sticky="ns")
        self.thumbnail_label = tk.Label(self.thumbnail_frame, text="Thumbnail will appear here")
        self.thumbnail_label.pack(padx=5, pady=5)

        # --- Floating Info Label ---
        self.info_label = tk.Label(self, text="", bg="yellow", anchor="ne")
        # Place the info label in the upper right corner
        self.info_label.place(relx=1.0, rely=0.0, anchor="ne")

    def bind_events(self):
        # Bind the mouse events for panning and zooming.
        self.canvas.bind("<ButtonPress-2>", self.on_mouse_press)
        self.canvas.bind("<B2-Motion>", self.on_mouse_drag)
        self.canvas.bind("<MouseWheel>", self.on_mouse_wheel)  # Windows
        # (On Linux you might need to bind Button-4 and Button-5.)

    # -------------------------------------------------------------------------
    # File Menu Functions
    # -------------------------------------------------------------------------
    def open_file(self):
        filetypes = [("Image files", "*.tif *.tiff *.png *.jpg *.jpeg *.pdf")]
        filename = filedialog.askopenfilename(title="Open file", filetypes=filetypes)
        if filename:
            ext = os.path.splitext(filename)[1].lower()
            # If the file is a PDF, convert it using ImageMagick or GraphicsMagick.
            if ext == ".pdf":
                tmp_file = "temp_converted.png"
                try:
                    # The 'convert' command should be available on your system.
                    subprocess.check_call(["convert", filename, tmp_file])
                    filename = tmp_file
                except Exception as e:
                    messagebox.showerror("Error", f"PDF conversion failed:\r\n{e}")
                    return
            try:
                self.current_image = Image.open(filename)
            except Exception as e:
                messagebox.showerror("Error", f"Cannot open image:\r\n{e}")
                return

            # Generate and display the thumbnail.
            self.generate_thumbnail(self.current_image)
            # Display the full image on the canvas.
            self.display_image(self.current_image)

    def generate_thumbnail(self, image):
        # Create a thumbnail (max dimension 240)
        thumb = image.copy()
        thumb.thumbnail((240, 240))
        self.thumbnail_photo = ImageTk.PhotoImage(thumb)
        self.thumbnail_label.config(image=self.thumbnail_photo)

    def display_image(self, image):
        # Reset zoom factor and show the image in the canvas.
        self.zoom_factor = 1.0
        self.canvas_image = ImageTk.PhotoImage(image)
        self.canvas.delete("all")
        self.image_id = self.canvas.create_image(0, 0, anchor="nw", image=self.canvas_image)
        self.canvas.config(scrollregion=self.canvas.bbox(tk.ALL))

    # -------------------------------------------------------------------------
    # Mouse Pan and Zoom Functions
    # -------------------------------------------------------------------------
    def on_mouse_press(self, event):
        self.scan_mark_x = event.x
        self.scan_mark_y = event.y

    def on_mouse_drag(self, event):
        dx = event.x - self.scan_mark_x
        dy = event.y - self.scan_mark_y
        self.canvas.move(self.image_id, dx, dy)
        self.scan_mark_x = event.x
        self.scan_mark_y = event.y

    def on_mouse_wheel(self, event):
        # On mouse wheel roll, zoom in or out.
        if event.delta > 0:
            self.zoom_in()
        else:
            self.zoom_out()

    def zoom_full_extent(self):
        if self.current_image:
            # Resize image to fit within the current canvas size.
            canvas_width = self.canvas.winfo_width()
            canvas_height = self.canvas.winfo_height()
            img_width, img_height = self.current_image.size
            scale = min(canvas_width / img_width, canvas_height / img_height)
            self.zoom_factor = scale
            self.apply_zoom()

    def zoom_1_1(self):
        if self.current_image:
            self.zoom_factor = 1.0
            self.apply_zoom()

    def zoom_in(self):
        if self.current_image:
            self.zoom_factor *= 1.1  # Increase by 10%
            self.apply_zoom()

    def zoom_out(self):
        if self.current_image:
            self.zoom_factor /= 1.1  # Decrease by 10%
            self.apply_zoom()

    def apply_zoom(self):
        # Resize the current image based on the zoom factor and redraw.
        img_width, img_height = self.current_image.size
        new_size = (int(img_width * self.zoom_factor), int(img_height * self.zoom_factor))
        resized = self.current_image.resize(new_size, Image.LANCZOS)
        self.canvas_image = ImageTk.PhotoImage(resized)
        self.canvas.delete("all")
        self.image_id = self.canvas.create_image(0, 0, anchor="nw", image=self.canvas_image)
        self.canvas.config(scrollregion=self.canvas.bbox(tk.ALL))
        # (Optionally, update a miniature “overview” box on the thumbnail.)

    # -------------------------------------------------------------------------
    # Georeference Menu Functions
    # -------------------------------------------------------------------------
    def set_scale(self):
        # Opens a dialog to enter an integer scale; blank clears it.
        result = simpledialog.askstring("Set Scale", "Enter scale (integer) [blank to clear]:")
        if result is not None:
            if result.strip() == "":
                self.scale_value = None
                self.update_info_label()
            else:
                try:
                    self.scale_value = int(result)
                    # Check the value
                    if self.scale_value < 1:
                        raise ValueError
                    self.update_info_label()
                except ValueError:
                    messagebox.showerror("Invalid input", "Scale must be a positive integer.")
                    self.set_scale()
        #self.update_info_label()

    def set_projection(self):
        # Opens a dialog to enter a WKID; blank clears the projection.
        result = simpledialog.askstring("Set Projection", "Enter WKID (EPSG) for projection [blank to clear]:")
        if result is not None:
            if result.strip() == "":
                self.projection_value = None
                self.projection_units = None
            else:
                self.projection_value = result.strip()
                # For demonstration, we assign units based on WKID.
                # In a real app you would query a projection library.
                self.projection_units = "degrees" if self.projection_value == "4326" else "meters"
        self.update_info_label()

    def update_info_label(self):
        # Display the current scale and projection in the upper right of the window.
        info_text = ""
        if self.scale_value is not None:
            info_text += f"Scale: {self.scale_value}  "
        if self.projection_value is not None:
            info_text += f"Projection: {self.projection_value} ({self.projection_units})"
        self.info_label.config(text=info_text)

    def set_reference_points(self):
        # Instruct the user to click on the image to define a reference point.
        messagebox.showinfo("Reference Points", "Click on the image to set a reference point.")
        self.canvas.bind("<Button-1>", self.add_reference_point)

    def add_reference_point(self, event):
        # Record the pixel coordinates (and convert to inches, 72 dpi).
        pixel_x, pixel_y = event.x, event.y
        inch_x, inch_y = pixel_x / 72.0, pixel_y / 72.0

        # Ask the user to enter the corresponding map coordinates.
        coord_str = simpledialog.askstring("Map Coordinates", "Enter map coordinates as 'x,y':")
        if coord_str:
            try:
                map_x, map_y = map(float, coord_str.split(","))
                self.ref_points.append((pixel_x, pixel_y, map_x, map_y))
                messagebox.showinfo("Reference Points",
                                    f"Reference point added:\nPixel ({pixel_x}, {pixel_y}) -> Map ({map_x}, {map_y})")
            except Exception as e:
                messagebox.showerror("Error", "Invalid map coordinates. Please use the format x,y")
        # Unbind so that each click is handled only once (or modify to allow multiple points).
        self.canvas.unbind("<Button-1>")
        # Update the floating info with the number of reference points.
        count = len(self.ref_points)
        self.info_label.config(text=f"{self.info_label['text']} | Ref Points: {count}")

    def set_bounding_box(self):
        # Only enable if at least 3 reference points exist.
        if len(self.ref_points) < 3:
            messagebox.showerror("Error", "At least 3 reference points are required to set a bounding box.")
            return
        messagebox.showinfo("Bounding Box", "Click on the image to set bounding box points.")
        self.bounding_box_points = []
        self.canvas.bind("<Button-1>", self.add_bounding_box_point)

    def add_bounding_box_point(self, event):
        # Record bounding box pixel coordinates (and convert to inches if needed).
        pixel_x, pixel_y = event.x, event.y
        self.bounding_box_points.append((pixel_x, pixel_y))
        count = len(self.bounding_box_points)
        messagebox.showinfo("Bounding Box", f"Bounding box point {count} added at pixel ({pixel_x}, {pixel_y}).")
        # After three points, unbind and (dummy) calculate map coordinates.
        if count == 3:
            self.canvas.unbind("<Button-1>")
            # Dummy trilateration conversion; replace with your own calculations.
            self.bounding_box_map_coords = [(px, py) for px, py in self.bounding_box_points]
            messagebox.showinfo("Bounding Box", "Bounding box set (dummy conversion).")

    def save_georef_info(self):
        # Save reference point and bounding box info to a tab-delimited text file.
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
