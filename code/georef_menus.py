"""Menu and toolbar builders for the Simple Georef GUI."""

import tkinter as tk
from tkinter import ttk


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
        ("Open", callbacks["open_file"]),
        ("Full Extent", callbacks["zoom_full_extent"]),
        ("Zoom 1:1", callbacks["zoom_1_1"]),
        ("Zoom +", callbacks["zoom_in"]),
        ("Zoom -", callbacks["zoom_out"]),
        ("Add Ref", callbacks["define_reference_point"]),
        ("BBox", callbacks["define_bounding_box"]),
        ("Set Scale", callbacks["set_scale"]),
        ("Set CRS", callbacks["set_projection"]),
        ("Save", callbacks["save_georef_info"]),
    ]

    for idx, (text, command) in enumerate(button_specs):
        btn = ttk.Button(toolbar, text=text, command=command)
        btn.grid(row=0, column=idx, padx=3, pady=2)
        buttons[text] = btn

    return toolbar, buttons
