"""Menu and toolbar builders for the Simple Georef GUI."""
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk


def create_menubar(root, callbacks):
    """Build the main menubar using callbacks provided by the controller."""
    menubar = tk.Menu(root)

    file_menu = tk.Menu(menubar, tearoff=0)
    file_menu.add_command(label="Open Image...", command=callbacks["open_file"], accelerator="Ctrl+O")
    file_menu.add_separator()
    file_menu.add_command(label="Exit", command=callbacks["exit"], accelerator="Alt+F4")
    menubar.add_cascade(label="File", menu=file_menu)

    view_menu = tk.Menu(menubar, tearoff=0)
    view_menu.add_command(label="Zoom to Full Extent", command=callbacks["zoom_full_extent"], accelerator="Ctrl+0")
    view_menu.add_command(label="Zoom 1:1 resolution", command=callbacks["zoom_1_1"], accelerator="Shift+Ctrl+0")
    view_menu.add_command(label="Zoom in", command=callbacks["zoom_in"], accelerator="+")
    view_menu.add_command(label="Zoom out", command=callbacks["zoom_out"], accelerator="-")
    menubar.add_cascade(label="View", menu=view_menu)

    georef_menu = tk.Menu(menubar, tearoff=0)
    georef_menu.add_command(label="Add reference point", command=callbacks["define_reference_point"])
    georef_menu.add_command(label="Define bounding box", command=callbacks["define_bounding_box"])
    georef_menu.add_separator()
    georef_menu.add_command(label="Set scale", command=callbacks["set_scale"])
    georef_menu.add_command(label="Set Projection", command=callbacks["set_projection"])
    georef_menu.add_separator()
    georef_menu.add_command(label="Save georeferencing info", command=callbacks["save_georef_info"])
    menubar.add_cascade(label="Georeference", menu=georef_menu)

    root.config(menu=menubar)
    # Expose commonly used menus so callers can append additional actions.
    menubar.file_menu = file_menu
    menubar.view_menu = view_menu
    menubar.georef_menu = georef_menu
    return menubar


def create_toolbar(parent, callbacks):
    """Create a toolbar frame populated with common georeferencing actions."""
    toolbar = ttk.Frame(parent)
    buttons = {}

    button_specs = [
        ("Open Image", callbacks["open_file"], "code/assets/FolderOpen_e838.png"),
        ("Full Extent", callbacks["zoom_full_extent"], "code/assets/FitPage_e9a6.png"),
        ("Zoom 1:1", callbacks["zoom_1_1"], "code/assets/Zoom1-1_e71e.png"),
        ("Zoom +", callbacks["zoom_in"], "code/assets/ZoomIn_e8a3.png"),
        ("Zoom -", callbacks["zoom_out"], "code/assets/ZoomOut_e71f.png"),
        ("Add Ref Point", callbacks["define_reference_point"], "code/assets/ClicktoDo_eb1d.png"),
        ("Draw Bounding Box", callbacks["define_bounding_box"], "code/assets/RectangularClipping_f407.png"),
        ("Set Scale", callbacks["set_scale"], "code/assets/Unit_ecc6.png"),
        ("Set CRS", callbacks["set_projection"], "code/assets/TiltUp_e809.png"),
        ("Save Georef Info", callbacks["save_georef_info"], "code/assets/SaveAs_e792.png"),
    ]

    for idx, (text, command, image) in enumerate(button_specs):
        button_image = Image.open(image).resize((32, 32))
        button_photo = ImageTk.PhotoImage(button_image)
        btn = ttk.Button(toolbar, text="", command=command, image=button_photo, padding=0)
        btn.image = button_photo
        btn.grid(row=0, column=idx, padx=1, pady=1)
        buttons[text] = btn

    return toolbar, buttons
