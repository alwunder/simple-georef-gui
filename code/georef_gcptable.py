"""Custom Tkinter Treeview for Ground Control Point table for Simple Georef GUI."""

import tkinter as tk
from tkinter import font as tkfont, ttk
from typing import Callable, Dict, Iterable, List, Optional, Tuple


class TreeviewGcpTable(ttk.Treeview):
    """Treeview subclass with checkbox and cell editing support for GCP rows."""

    def __init__(
        self,
        master=None,
        toggle_callback: Optional[Callable[[str, bool], None]] = None,
        edit_callback: Optional[Callable[[str, int, str], None]] = None,
        **kwargs,
    ):
        super().__init__(master, **kwargs)
        self._checkbox_states: Dict[str, bool] = {}
        self.toggle_callback = toggle_callback
        self.edit_callback = edit_callback

        self.checkbox_font = self._create_checkbox_font()
        self.checkbox_checked_char, self.checkbox_unchecked_char = (
            self._resolve_checkbox_glyphs(self.checkbox_font)
        )
        self._checkbox_labels: Dict[str, tk.Label] = {}

        self.bind("<Configure>", self._on_configure)
        self.bind("<ButtonRelease-1>", self._on_button_release, add="+")
        self.bind("<<TreeviewSelect>>", self._on_treeview_select, add="+")
        self.bind("<Double-1>", self.on_double_click)

        self.cell_entry: Optional[ttk.Entry] = None
        self._after_id: Optional[str] = None

    def on_double_click(self, event):
        region_clicked = self.identify_region(event.x, event.y)
        column_clicked = self.identify_column(event.x)
        row_clicked = self.identify_row(event.y)

        if region_clicked in ("separator"):
            max_width_char = 0
            for item_id in self.get_children():
                char_width = 0
                row_values = (self.item(item_id, "text"),) + self.item(item_id, "values")
                col_index = int(column_clicked[1:])
                if col_index >= 0 and col_index < len(row_values):
                    if col_index == 0:
                        header_text = self.heading("#0", "text")
                    else:
                        header_text = self.heading(col_index - 1, "text")
                    cell_content = str(row_values[col_index])
                    char_width = max(len(cell_content), len(header_text))
                    if char_width > max_width_char:
                        max_width_char = char_width
            if max_width_char > 0:
                max_width_pix = max_width_char * 6 + 6
                self.column(column_clicked, width=max_width_pix)

        editable_columns = {"#2", "#3", "#4", "#5"}
        if region_clicked in ("cell") and column_clicked in editable_columns:
            column_value_index = int(column_clicked[1:]) - 1
            selected_iid = self.focus()
            if not selected_iid:
                return
            selected_values_dict = self.item(selected_iid)
            if column_clicked == "#0":
                selected_cell_value = selected_values_dict.get("text")
            else:
                selected_cell_value = selected_values_dict.get("values")[column_value_index]
            column_bbox = self.bbox(selected_iid, column_clicked)
            if not column_bbox:
                return
            self.cell_entry = ttk.Entry(self)
            self.cell_entry.editing_column_index = column_value_index
            self.cell_entry.editing_column_id = column_clicked
            self.cell_entry.editing_item_iid = selected_iid
            self.cell_entry.insert(0, selected_cell_value)
            self.cell_entry.select_range(0, tk.END)
            self.cell_entry.focus()
            self.cell_entry.bind("<FocusOut>", self._on_focus_out)
            self.cell_entry.bind("<Return>", self._on_enter_pressed)
            self.cell_entry.place(x=column_bbox[0], y=column_bbox[1], w=column_bbox[2], h=column_bbox[3])

    def _on_focus_out(self, event=None):
        if self.cell_entry:
            self.cell_entry.destroy()
            self.cell_entry = None

    def _on_enter_pressed(self, event):
        if not self.cell_entry:
            return
        updated_cell_value = self.cell_entry.get()
        selected_iid = self.cell_entry.editing_item_iid
        column_index = self.cell_entry.editing_column_index

        if column_index == -1:
            self.item(selected_iid, text=updated_cell_value)
        else:
            current_values = list(self.item(selected_iid).get("values"))
            current_values[column_index] = updated_cell_value
            self.item(selected_iid, values=current_values)

        if callable(self.edit_callback):
            try:
                self.edit_callback(selected_iid, column_index, updated_cell_value)
            except Exception:
                pass

        self.cell_entry.destroy()
        self.cell_entry = None

    def insert(
        self,
        parent: str = "",
        index: str = "end",
        iid: Optional[str] = None,
        checked: bool = False,
        disabled: bool = False,
        **kw,
    ):
        item_id = super().insert(parent, index, iid=iid, **kw)
        self._checkbox_states[item_id] = checked
        if not hasattr(self, "_disabled_checkboxes"):
            self._disabled_checkboxes = {}
        if not hasattr(self, "_checkbox_default_fg"):
            try:
                sample_label = tk.Label(self)
                self._checkbox_default_fg = sample_label.cget("fg")
                sample_label.destroy()
            except Exception:
                self._checkbox_default_fg = "black"
        self._disabled_checkboxes[item_id] = bool(disabled)
        self._ensure_checkbox_label(item_id)
        self._update_checkbox_display(item_id)
        self.after_idle(self._update_checkbox_positions)
        return item_id

    def _update_checkbox_display(self, item_id: str):
        if item_id not in self._checkbox_states:
            return
        label = (
            self.checkbox_checked_char
            if self._checkbox_states[item_id]
            else self.checkbox_unchecked_char
        )
        try:
            self.item(item_id, text="")
        except tk.TclError:
            return
        checkbox_label = self._checkbox_labels.get(item_id)
        if checkbox_label:
            is_disabled = getattr(self, "_disabled_checkboxes", {}).get(item_id, False)
            default_fg = getattr(self, "_checkbox_default_fg", None) or checkbox_label.cget("fg")
            checkbox_label.configure(
                text=label,
                fg="#888888" if is_disabled else default_fg,
                cursor="arrow" if is_disabled else "hand2",
            )

    def _ensure_checkbox_label(self, item_id: str):
        if item_id in self._checkbox_labels:
            return
        style = ttk.Style(self)
        tree_bg = (
            style.lookup("Treeview", "fieldbackground")
            or style.lookup("Treeview", "background")
            or "white"
        )
        checkbox_label = tk.Label(
            self,
            font=self.checkbox_font,
            text=self.checkbox_unchecked_char,
            bd=0,
            highlightthickness=0,
            pady=0,
            padx=0,
            relief="flat",
            cursor="hand2",
            bg=tree_bg,
        )
        checkbox_label.bind(
            "<Button-1>", lambda _event, iid=item_id: self._toggle_checkbox(iid)
        )
        self._checkbox_labels[item_id] = checkbox_label

    def _enforce_min_tree_col_width(self):
        try:
            cur_width = int(self.column("#0", "width"))
        except tk.TclError:
            return
        if cur_width < 40:
            self.column("#0", width=40)

    def _on_configure(self, event=None):
        if self._after_id:
            self.after_cancel(self._after_id)
        self._after_id = self.after_idle(self._refresh_entry)
        self.after_idle(self._update_checkbox_positions)

    def _refresh_entry(self, event=None):
        if self._after_id:
            self.after_cancel(self._after_id)
        try:
            if self.cell_entry:
                item_id = self.cell_entry.editing_item_iid
                column_id = getattr(self.cell_entry, "editing_column_id", None)
                bbox = self.bbox(item_id, column_id)
                if not bbox:
                    self.cell_entry.place_forget()
                else:
                    x, y, width, height = bbox
                    self.cell_entry.place(x=x, y=y, width=width, height=height)
        except Exception:
            pass

    def _on_button_release(self, event):
        if self.identify_region(event.x, event.y) == "tree" and self.identify_column(event.x) == "#0":
            item_id = self.identify_row(event.y)
            if item_id:
                self._toggle_checkbox(item_id)
        self.after_idle(self._on_tree_col_resized)

    def _on_tree_col_resized(self):
        self._enforce_min_tree_col_width()
        self.after_idle(self._update_checkbox_positions)

    def _on_treeview_select(self, event=None):
        self._after_id = self.after_idle(self._refresh_entry)

    def _on_vertical_scroll(self):
        self.after_idle(self._refresh_entry)
        self.after_idle(self._update_checkbox_positions)

    def yview(self, *args):
        result = super().yview(*args)
        self._on_vertical_scroll()
        return result

    def _toggle_checkbox(self, item_id: str):
        if getattr(self, "_disabled_checkboxes", {}).get(item_id, False):
            return
        if item_id not in self._checkbox_states:
            return
        self._checkbox_states[item_id] = not self._checkbox_states[item_id]
        self._update_checkbox_display(item_id)
        enabled = self._checkbox_states[item_id]
        if callable(self.toggle_callback):
            self.toggle_callback(item_id, enabled)

    def clear_rows(self):
        self._checkbox_states.clear()
        if hasattr(self, "_disabled_checkboxes"):
            self._disabled_checkboxes.clear()
        for checkbox in self._checkbox_labels.values():
            try:
                checkbox.destroy()
            except tk.TclError:
                pass
        self._checkbox_labels.clear()
        for item in self.get_children():
            self.delete(item)

    def is_item_enabled(self, item_id: str) -> bool:
        if item_id in self._checkbox_states:
            return bool(self._checkbox_states[item_id])
        return False


    def _create_checkbox_font(self) -> tkfont.Font:
        available_families = set(tkfont.families(self))
        preferred_fonts = [
            "Segoe Fluent Icons",
            "Segoe MDL2 Assets",
            "Segoe UI Symbol",
        ]
        base_font = tkfont.nametofont("TkDefaultFont").copy()
        base_size = max(base_font.cget("size"), 10)
        for family in preferred_fonts:
            if family in available_families:
                return tkfont.Font(family=family, size=base_size + 2)
        base_font.configure(size=base_size + 2, weight="bold")
        return base_font

    def _resolve_checkbox_glyphs(self, font: tkfont.Font) -> Tuple[str, str]:
        family = font.cget("family").lower()
        if "segoe fluent" in family or "segoe mdl2" in family:
            return "\uE73A", "\uE739"
        return "☑", "☐"

    def _update_checkbox_positions(self):
        try:
            visible_items = self.get_children()
        except tk.TclError:
            return
        for item_id in visible_items:
            checkbox_label = self._checkbox_labels.get(item_id)
            if not checkbox_label:
                continue
            bbox = self.bbox(item_id, "#0")
            if not bbox:
                checkbox_label.place_forget()
                continue
            x, y, width, height = bbox
            label_width = checkbox_label.winfo_reqwidth()
            label_height = checkbox_label.winfo_reqheight()
            offset_x = x + (width - label_width) // 2
            offset_y = y + (height - label_height) // 2
            checkbox_label.place(x=offset_x, y=offset_y)


def setup_gcp_tree_styles(style: ttk.Style):
    tree_bg = (
        style.lookup("Treeview", "fieldbackground")
        or style.lookup("Treeview", "background")
        or "white"
    )
    tree_sel_bg = (
        style.lookup("Treeview", "selectbackground")
        or style.lookup("Treeview", "background")
        or tree_bg
    )
    style.configure(
        "TreeviewCheckbutton.TCheckbutton",
        background=tree_bg,
        borderwidth=0,
        relief="flat",
        padding=0,
    )
    style.configure(
        "TreeviewCheckbuttonSelected.TCheckbutton",
        background=tree_sel_bg,
        borderwidth=0,
        relief="flat",
        padding=0,
    )
    style.map(
        "TreeviewCheckbutton.TCheckbutton",
        background=[("active", tree_bg), ("disabled", tree_bg)],
    )
    style.map(
        "TreeviewCheckbuttonSelected.TCheckbutton",
        background=[("active", tree_sel_bg), ("disabled", tree_sel_bg)],
    )


class GcpTablePanel(ttk.Frame):
    """Container widget exposing helper methods for the ground control point table."""

    def __init__(self, master=None, on_row_toggle: Optional[Callable[[Iterable[Dict[str, float]]], None]] = None, **kwargs):
        super().__init__(master, **kwargs)
        self.on_row_toggle = on_row_toggle
        style = ttk.Style(self)
        setup_gcp_tree_styles(style)
        self.columns = (
            "id",
            "image_i",
            "image_j",
            "map_x",
            "map_y",
            "dx_pixels",
            "dy_pixels",
            "residual_px",
        )
        self.use_map_units = False
        self.map_unit_label = "map units"
        self.latest_metrics = {}
        self.tree = TreeviewGcpTable(
            self,
            columns=self.columns,
            show="tree headings",
            selectmode="browse",
            height=8,
            toggle_callback=self._on_checkbox_changed,
            edit_callback=self._on_cell_value_changed,
        )
        self.tree.heading("#0", text="Enabled")
        self.tree.column("#0", width=72, minwidth=60, anchor="center", stretch=False)

        self.tree.heading("id", text="ID")
        self.tree.heading("image_i", text="Image X")
        self.tree.heading("image_j", text="Image Y")
        self.tree.heading("map_x", text="Map X")
        self.tree.heading("map_y", text="Map Y")
        self._update_metric_headers()
        for col in self.columns:
            if col == "id":
                self.tree.column(col, width=30, minwidth=30, anchor="center", stretch=False)
            else:
                self.tree.column(col, anchor="center", width=80, stretch=True)

        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)

        def _on_tree_scroll(first: str, last: str):
            scrollbar.set(first, last)
            self.tree._on_vertical_scroll()

        self.tree.configure(yscrollcommand=_on_tree_scroll)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

    def _format_float(self, value: Optional[float]) -> str:
        if value is None:
            return ""
        try:
            return f"{float(value):.3f}"
        except Exception:
            return str(value)

    def add_gcp_row(
        self,
        gcp_id: int,
        image_i: float,
        image_j: float,
        map_x: float,
        map_y: float,
        dx_pixels: Optional[float] = None,
        dy_pixels: Optional[float] = None,
        residual_px: Optional[float] = None,
        enabled: bool = True,
        disabled: bool = False,
    ) -> str:
        iid = f"gcp-{gcp_id}"
        values = (
            gcp_id,
            self._format_float(image_i),
            self._format_float(image_j),
            self._format_float(map_x),
            self._format_float(map_y),
            self._format_float(dx_pixels),
            self._format_float(dy_pixels),
            self._format_float(residual_px),
        )
        return self.tree.insert(
            "", "end", iid=iid, text="", values=values, checked=enabled, disabled=disabled
        )

    def clear_rows(self):
        self.tree.clear_rows()

    def _on_checkbox_changed(self, _item_id: str, _enabled: bool):
        if callable(self.on_row_toggle):
            self.on_row_toggle(self.get_enabled_gcps())

    def _on_cell_value_changed(self, _item_id: str, _column_index: int, _value: str):
        if callable(self.on_row_toggle):
            self.on_row_toggle(self.get_enabled_gcps())

    def get_enabled_gcps(self) -> List[Dict[str, float]]:
        enabled_rows: List[Dict[str, float]] = []
        for item_id in self.tree.get_children():
            if not self.tree.is_item_enabled(item_id):
                continue
            values = self.tree.item(item_id, "values")
            try:
                gcp_entry = {
                    "id": int(values[0]),
                    "image_i": float(values[1]),
                    "image_j": float(values[2]),
                    "map_x": float(values[3]),
                    "map_y": float(values[4]),
                    "dx_pixels": float(values[5]) if values[5] != "" else None,
                    "dy_pixels": float(values[6]) if values[6] != "" else None,
                    "residual_px": float(values[7]) if values[7] != "" else None,
                }
            except Exception:
                continue
            enabled_rows.append(gcp_entry)
        return enabled_rows

    def get_all_gcps(self) -> List[Dict[str, float]]:
        all_rows: List[Dict[str, float]] = []
        for item_id in self.tree.get_children():
            values = self.tree.item(item_id, "values")
            try:
                gcp_entry = {
                    "id": int(values[0]),
                    "image_i": float(values[1]),
                    "image_j": float(values[2]),
                    "map_x": float(values[3]),
                    "map_y": float(values[4]),
                    "dx_pixels": float(values[5]) if values[5] != "" else None,
                    "dy_pixels": float(values[6]) if values[6] != "" else None,
                    "residual_px": float(values[7]) if values[7] != "" else None,
                    "enabled": self.tree.is_item_enabled(item_id),
                }
            except Exception:
                continue
            all_rows.append(gcp_entry)
        return all_rows

    def update_gcp_metrics(self, metrics, use_map_units: Optional[bool] = None, map_unit_label: Optional[str] = None):
        self.latest_metrics = metrics or {}
        if use_map_units is not None:
            self.use_map_units = bool(use_map_units)
        if map_unit_label:
            self.map_unit_label = map_unit_label
        self._update_metric_headers()
        self._apply_metrics()

    def set_metric_display_mode(self, use_map_units: bool, map_unit_label: Optional[str] = None):
        self.use_map_units = bool(use_map_units)
        if map_unit_label:
            self.map_unit_label = map_unit_label
        self._update_metric_headers()
        self._apply_metrics()

    def _apply_metrics(self):
        for item_id in self.tree.get_children():
            values = list(self.tree.item(item_id, "values"))
            gcp_id = int(values[0])
            metric_values = self.latest_metrics.get(gcp_id)
            if metric_values:
                if self.use_map_units:
                    values[5] = self._format_float(metric_values.get("dx_map"))
                    values[6] = self._format_float(metric_values.get("dy_map"))
                    values[7] = self._format_float(metric_values.get("residual_map"))
                else:
                    values[5] = self._format_float(metric_values.get("dx_pixels"))
                    values[6] = self._format_float(metric_values.get("dy_pixels"))
                    values[7] = self._format_float(metric_values.get("residual_px"))
            else:
                values[5] = ""
                values[6] = ""
                values[7] = ""
            self.tree.item(item_id, values=tuple(values))

    def refresh_checkbox_positions(self):
        for item_id in self.tree.get_children():
            self.tree._update_checkbox_display(item_id)

    def _update_metric_headers(self):
        if self.use_map_units:
            unit_label = self.map_unit_label or "map units"
            self.tree.heading("dx_pixels", text=f"dX ({unit_label})")
            self.tree.heading("dy_pixels", text=f"dY ({unit_label})")
            self.tree.heading("residual_px", text=f"Residual ({unit_label})")
        else:
            self.tree.heading("dx_pixels", text="dX (pixels)")
            self.tree.heading("dy_pixels", text="dY (pixels)")
            self.tree.heading("residual_px", text="Residual (pixels)")
