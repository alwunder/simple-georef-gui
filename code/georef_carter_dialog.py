"""Tkinter dialog for entering a Tennessee Carter coordinate."""

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from .tn_cc_converter_module import carter_to_nad27


_TOWNSHIP_OPTIONS = tuple(f"{number}S" for number in range(1, 20)) + ("A", "B", "C")


class CarterCoordinateDialog(simpledialog.Dialog):
    """Collect and validate one Carter coordinate for NAD27 conversion."""

    def __init__(self, parent, initial_values=None):
        initial_values = initial_values if isinstance(initial_values, dict) else {}
        self.section_var = tk.StringVar(value=str(initial_values.get("section", "")))
        self.township_var = tk.StringVar(value=str(initial_values.get("township", "")))
        self.range_var = tk.StringVar(value=str(initial_values.get("range", "")))
        self.ns_feet_var = tk.StringVar(value=str(initial_values.get("ns_feet", "")))
        self.ns_line_var = tk.StringVar(value=str(initial_values.get("ns_line", "FSL")))
        self.ew_feet_var = tk.StringVar(value=str(initial_values.get("ew_feet", "")))
        self.ew_line_var = tk.StringVar(value=str(initial_values.get("ew_line", "FWL")))
        self._converted_coordinate = None
        super().__init__(parent, title="Tennessee Carter Coordinate")

    def body(self, master):
        """Build the Carter coordinate input controls."""
        ttk.Label(
            master,
            text=(
                "Enter the Carter section, township, range, and footage from "
                "the applicable section lines. Distances are U.S. survey feet; "
                "use FSL/FNL for N-S and FWL/FEL for E-W."
            ),
            wraplength=430,
            justify="left",
        ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 12))

        ttk.Label(master, text="Section:").grid(row=1, column=0, sticky="e", padx=(0, 6))
        section_entry = ttk.Spinbox(
            master,
            from_=1,
            to=25,
            width=10,
            textvariable=self.section_var,
        )
        section_entry.grid(row=1, column=1, sticky="w")

        ttk.Label(master, text="Township:").grid(row=1, column=2, sticky="e", padx=(16, 6))
        ttk.Combobox(
            master,
            textvariable=self.township_var,
            values=_TOWNSHIP_OPTIONS,
            state="readonly",
            width=10,
        ).grid(row=1, column=3, sticky="w")

        ttk.Label(master, text="Range:").grid(row=2, column=0, sticky="e", padx=(0, 6), pady=(8, 0))
        ttk.Entry(master, width=12, textvariable=self.range_var).grid(
            row=2,
            column=1,
            sticky="w",
            pady=(8, 0),
        )
        ttk.Label(master, text="Example: 47E or 2W").grid(
            row=2,
            column=2,
            columnspan=2,
            sticky="w",
            padx=(16, 0),
            pady=(8, 0),
        )

        footage_frame = ttk.LabelFrame(master, text="Footage from section lines")
        footage_frame.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(14, 0))

        ttk.Label(footage_frame, text="N-S distance:").grid(
            row=0,
            column=0,
            sticky="e",
            padx=(8, 6),
            pady=(8, 4),
        )
        ttk.Entry(footage_frame, width=14, textvariable=self.ns_feet_var).grid(
            row=0,
            column=1,
            sticky="w",
            pady=(8, 4),
        )
        ttk.Combobox(
            footage_frame,
            textvariable=self.ns_line_var,
            values=("FSL", "FNL"),
            state="readonly",
            width=7,
        ).grid(row=0, column=2, sticky="w", padx=(8, 8), pady=(8, 4))

        ttk.Label(footage_frame, text="E-W distance:").grid(
            row=1,
            column=0,
            sticky="e",
            padx=(8, 6),
            pady=(4, 8),
        )
        ttk.Entry(footage_frame, width=14, textvariable=self.ew_feet_var).grid(
            row=1,
            column=1,
            sticky="w",
            pady=(4, 8),
        )
        ttk.Combobox(
            footage_frame,
            textvariable=self.ew_line_var,
            values=("FWL", "FEL"),
            state="readonly",
            width=7,
        ).grid(row=1, column=2, sticky="w", padx=(8, 8), pady=(4, 8))

        return section_entry

    def buttonbox(self):
        """Build dialog buttons with a conversion-specific confirmation label."""
        box = ttk.Frame(self)
        ttk.Button(
            box,
            text="Use Coordinate",
            width=16,
            command=self.ok,
            default=tk.ACTIVE,
        ).pack(side=tk.LEFT, padx=5, pady=5)
        ttk.Button(box, text="Cancel", width=10, command=self.cancel).pack(
            side=tk.LEFT,
            padx=5,
            pady=5,
        )
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)
        box.pack()

    def validate(self):
        """Convert the entered coordinate and keep the dialog open on errors."""
        try:
            self._converted_coordinate = carter_to_nad27(
                section=self.section_var.get(),
                township=self.township_var.get(),
                range_=self.range_var.get(),
                ns_feet=self.ns_feet_var.get(),
                ns_line=self.ns_line_var.get(),
                ew_feet=self.ew_feet_var.get(),
                ew_line=self.ew_line_var.get(),
            )
        except ValueError as exc:
            messagebox.showerror("Invalid Carter Coordinate", str(exc), parent=self)
            return False
        return True

    def apply(self):
        """Return normalized inputs and the converted NAD27 coordinate."""
        coordinate = self._converted_coordinate
        self.result = {
            "section": int(self.section_var.get().strip()),
            "township": self.township_var.get().strip().upper(),
            "range": self.range_var.get().strip().upper(),
            "ns_feet": float(self.ns_feet_var.get()),
            "ns_line": self.ns_line_var.get().strip().upper(),
            "ew_feet": float(self.ew_feet_var.get()),
            "ew_line": self.ew_line_var.get().strip().upper(),
            "nad27_lat": coordinate.nad27_lat,
            "nad27_lon": coordinate.nad27_lon,
        }
