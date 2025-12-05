import tkinter as tk
from tkinter import ttk, messagebox
import random


class TreeviewGcpTable(ttk.Treeview):
    """
    Treeview subclass that overlays a ttk.Checkbutton in column #0 for every inserted item
    and places entries on cells when double-clicked to make editable.
    """

    def __init__(self, master=None, **kwargs):
        super().__init__(master, **kwargs)
        self._checkbuttons = {}  # item_id -> (var, checkbutton)

        # Minimum width for the tree column (#0)
        #self._min_tree_col_width = min_tree_col_width

        # Reposition checkbuttons when the treeview is resized
        self.bind("<Configure>", self._on_configure)

        # Detect column resize via heading separator drag
        # add="+" so we don't clobber other bindings
        self.bind("<ButtonRelease-1>", self._on_button_release, add="+")

        # Bind the row selection so the checkbox background can update too
        # add="+" so we don't clobber other bindings
        self.bind("<<TreeviewSelect>>", self._on_treeview_select, add="+")

        # Bind the double-click to on_double_click sub
        self.bind("<Double-1>", self.on_double_click)

        # Bind window size or position change to remove the entry widget
        #self.master.bind("<Configure>", self.on_window_resize)

        # A variable to hold a reference to the entry widget
        self.cell_entry = None
        # A variable to track the after job ID
        self._after_id = None


    def on_double_click(self, event):
        # Identify the region double-clicked
        region_clicked = self.identify_region(event.x, event.y)
        element_clicked = self.identify_element(event.x, event.y)
        column_clicked = self.identify_column(event.x)
        row_clicked = self.identify_row(event.y)
        
        # Choose what to do depending on region clicked
        if region_clicked in ("separator"):
            # Calculate optimal width based on content of the identified column
            max_width_char = 0

            for item_id in self.get_children():
                # Create a variable to store the number of characters in the header and cells
                char_width = 0
                print(f"item_id: {item_id}")
                # Record the values for the current row including the value in the tree column
                # Concatenate the tuples by "adding" them together (<single_value>,) + (<item1,>)
                row_values = (self.item(item_id, "text"),) + self.item(item_id, "values")
                print(f"row_values: {row_values}")
                # Assuming column_clicked is '#n', extract 'n' to get the index (0-based)
                col_index = int(column_clicked[1:])
                print(f"col_index: {col_index}")
                if col_index >= 0 and col_index < len(row_values):
                    # The header of the tree column (#0) has to be read specially
                    if col_index == 0:
                        header_text = self.heading("#0", "text")
                    else:
                        # Tricky: Subtract 1 from the col_index to return user-defined column headings (start at index 0)
                        header_text = self.heading(col_index - 1, "text")
                    print(f"header_text: {header_text}")
                    # Retrieve the contents of the cell in the current row
                    cell_content = str(row_values[col_index])
                    print(f"cell_content: {cell_content}")
                    # Determine the length of the longest string (in characters) 
                    char_width = max(len(cell_content), len(header_text))
                    print(f"char_width: {char_width}")
                    # Record the maximum number of characters in any of the column's cells
                    if char_width > max_width_char:
                        max_width_char = char_width
            # Report the maximum number of characters
            print(f"max_width (char): {max_width_char}")
            
            # Set the new width for the column (in pixels)
            if max_width_char > 0:
                # Estimate column width (accurate width requires more advanced text measurement or a heuristic)
                # For simplicity, use character count * average_char_width + padding
                max_width_pix = max_width_char * 6 + 6
                print(f"max_width_pix: {max_width_pix}")
                self.column(column_clicked, width=max_width_pix)

        if region_clicked in ("cell"):  # add "tree" to list to make tree column editable
            # Return column index for row values by subtracting 1 from column number
            # (column #1 is item index 0 in selected_values_dict)
            column_value_index = int(column_clicked[1:]) - 1

            # Returns the selected row iid, e.g., "I001"
            selected_iid = self.focus()

            # Returns the dictionary of the row including the text (column #0) and values (columns #1-#n) for the given iid
            selected_values_dict = self.item(selected_iid)
            
            # Return the cell value based on which column was clicked
            if column_clicked == "#0":
                selected_cell_value = selected_values_dict.get("text")
            else:
                selected_cell_value = selected_values_dict.get("values")[column_value_index]
            
            # Capture the bounding box info for the double-clicked cell
            column_bbox = self.bbox(selected_iid,  column_clicked)
            
            # Create an entry widget to edit the contents of a cell
            self.cell_entry = ttk.Entry(self)

            # Create variables we can use with the entry widget; cell column index and item iid
            self.cell_entry.editing_column_index = column_value_index
            self.cell_entry.editing_item_iid = selected_iid

            # Get the text to place into the entry
            self.cell_entry.insert(0, selected_cell_value)
            self.cell_entry.select_range(0, tk.END)
            
            # Focus on the cell
            self.cell_entry.focus()

            # Set bindings to respond to user actions while the entry is focused
            self.cell_entry.bind("<FocusOut>", self._on_focus_out)
            self.cell_entry.bind("<Return>", self._on_enter_pressed)

            # Place the entry widget on top of the double-clicked cell
            self.cell_entry.place(x=column_bbox[0], y=column_bbox[1], w=column_bbox[2], h=column_bbox[3])

            # Print some info to see whats being returned
            print(selected_cell_value, column_bbox)

            print(f"region: {region_clicked}; element: {element_clicked}; column: {column_clicked}; row: {row_clicked}; data_dict: {selected_values_dict}")

    # ---------------------------
    # Handle entry events
    # ---------------------------
    def _on_focus_out(self, event=None):
        self.cell_entry.destroy()
        #event.widget.destroy()


    def _on_enter_pressed(self, event):
        # Get the text the user typed into the entry
        updated_cell_value = self.cell_entry.get()

        # Item iid captured by the widget (e.g., I002)
        selected_iid = self.cell_entry.editing_item_iid
        # Column index captured by widget (e.g., -1 for tree, 0 for first user-defined column)
        column_index = self.cell_entry.editing_column_index

        if column_index == -1:
            self.item(selected_iid, text=updated_cell_value)
        else:
            current_values = self.item(selected_iid).get("values")
            current_values[column_index] = updated_cell_value
            self.item(selected_iid, values=current_values)
            #print(current_values)

        self.cell_entry.destroy()

    # ------------------------------
    # Override ttk.Treeview.insert()
    # ------------------------------
    def insert(self, parent='', index='end', iid=None, **kw):
        item_id = super().insert(parent, index, iid=iid, **kw)
        # Schedule checkbox creation after the item is actually drawn
        self.after_idle(self._create_checkbox_for_item, item_id)
        return item_id
    
    # ---------------------------
    # Checkbox creation and style
    # ---------------------------
    def _create_checkbox_for_item(self, item_id):
        # Avoid duplicate checkbuttons
        if item_id in self._checkbuttons:
            return

        bbox = self.bbox(item_id, column="#0")
        if not bbox:
            # Item might not be visible yet; try again shortly (50 ms)
            self.after(50, self._create_checkbox_for_item, item_id)
            return

        x, y, width, height = bbox

        var = tk.BooleanVar(value=False)

        cb = ttk.Checkbutton(
            self,
            variable=var,
            command=lambda i=item_id, v=var: self._on_checkbox_toggle(i, v),
            style="TreeviewCheckbutton.TCheckbutton",   # Style call
            takefocus=0,                                # Optional, avoids focus ring
        )

        # Place the checkbox centered inside the cell
        size = min(width, height)
        size = max(size, 20)  # avoid tiny checkboxes

        cb.place(x=x + width / 2 - size / 4, y= y + height / 2 - size / 2, width=size, height=size)

        self._checkbuttons[item_id] = (var, cb)

        # Make sure its style matches current row selection
        self._update_checkbox_style_for_item(item_id)
    

    def _update_checkbox_style_for_item(self, item_id):
        """
        Apply the appropriate checkbutton style depending on whether
        the Treeview row is selected.
        """
        if item_id not in self._checkbuttons:
            return

        _, cb = self._checkbuttons[item_id]

        if item_id in self.selection():
            style_name = "TreeviewCheckbuttonSelected.TCheckbutton"
        else:
            style_name = "TreeviewCheckbutton.TCheckbutton"

        cb.configure(style=style_name)

    
    # --------------------------
    # Enforce min width on #0
    # --------------------------
    def _enforce_min_tree_col_width(self):  # NEW
        try:
            cur_width = int(self.column("#0", "width"))
        except tk.TclError:
            return
        if cur_width < 40:
            self.column("#0", width=40)

    # --------------------------
    # Reposition on resize
    # --------------------------
    def _on_configure(self, event=None):
        """Handler for the window resize event."""
        # Refresh the checkboxes
        self.after_idle(self._refresh_all_checkbuttons)
        
        # Destroy any active entry widgets
        # Cancel any previous pending destroy calls
        if self._after_id:
            self.after_cancel(self._after_id)
        
        # Schedule the destruction of the entry widget after other things are complete
        # This works around the issue with calling destroy() during the event callback
        #self._after_id = self.after_idle(self._destroy_entry_safely)
        self._after_id = self.after_idle(self._refresh_entry)

    def _refresh_all_checkbuttons(self):
        for item_id, (var, cb) in self._checkbuttons.items():
            bbox = self.bbox(item_id, column="#0")
            if not bbox:
                # Item not visible (scrolled out, etc.)
                cb.place_forget()
            else:
                x, y, width, height = bbox
                size = min(width, height)
                size = max(size, 20)
                cb.place(x=x + width / 2 - size / 4, y=y + height / 2 - size / 2, width=size, height=size)
    
    def _refresh_entry(self, event=None):
        """Resize the entry if the column changes width"""
        # Cancel any previous pending destroy calls
        if self._after_id:
            self.after_cancel(self._after_id)
        try:
            if self.cell_entry: # Only fire if there is an active entry
                # Item iid captured by the widget (e.g., I002)
                item_id = self.cell_entry.editing_item_iid
                # Column index captured by widget (e.g., -1 for tree, 0 for first user-defined column)
                column_index = self.cell_entry.editing_column_index
                # Get the bounding box
                bbox = self.bbox(item_id, column_index)
                if not bbox:
                    # Item not visible (scrolled out, etc.)
                    self.cell_entry.place_forget()
                else:
                    x, y, width, height = bbox
                    self.cell_entry.place(x=x, y=y, width=width, height=height)
        except:
            pass
        
        # Destroy any active entry widgets
        #self._after_id = self.after_idle(self._destroy_entry_safely)
    
    def _destroy_entry_safely(self):
        """Destroys the entry widget if it exists and resets the reference."""
        # Clear the after ID once the function is called
        if self._after_id:
            self._after_id = None
            
        if self.cell_entry is not None:
            self.cell_entry.destroy()
            self.cell_entry = None  # Crucial to reset the reference after destruction
            print("Entry widget destroyed.")
    
    # --------------------------
    # Column-resize detection
    # --------------------------
    def _on_button_release(self, event):
        """
        Called on any left-button release inside the Treeview.

        We don't rely on the pointer still being over the 'separator' region,
        because during a resize drag the mouse can easily leave that zone
        before the release event fires.

        Instead, we simply schedule a pass that:
          - enforces the minimum width on column #0
          - refreshes checkbox placements based on the new bbox
        """
        self.after_idle(self._on_tree_col_resized)

    def _on_tree_col_resized(self):
        self._enforce_min_tree_col_width()
        self._refresh_all_checkbuttons()

    # --------------------------
    # Row selection handler
    # --------------------------
    def _on_treeview_select(self, event=None):  # NEW / UPDATED
        """
        Sync checkbox background with Treeview row selection.

        We ONLY change the style (background), not the BooleanVar or
        the checkbutton's 'selected' state, so the check mark itself
        is controlled purely by the variable / user clicks.
        """
        for item_id in list(self._checkbuttons.keys()):
            self._update_checkbox_style_for_item(item_id)


    # --------------------------
    # Checkbox toggle handler
    # --------------------------
    def _on_checkbox_toggle(self, item_id, var):
        enabled = var.get()
        state = "ENABLED" if enabled else "DISABLED"

        item_values = self.item(item_id, "values")
        item_text = item_id[1:]

        msg = (
            f"Row '{item_text}' is now {state}.\n\n"
            f"Values: {item_values}"
        )
        messagebox.showinfo("Row state changed", msg)


def add_random_rows(tree: TreeviewGcpTable, count=3):
    for i in range(count):
        v1 = random.randint(0, 100)
        v2 = random.randint(0, 100)
        v3 = random.randint(0, 100)
        v4 = random.randint(0, 100)
        v5 = random.randint(0, 100)
        v6 = random.randint(0, 100)
        v7 = random.randint(0, 100)
        v8 = random.randint(0, 100)
        #label = f"Row {len(tree.get_children()) + 1}"
        label=""

        # Insert row; TreeviewGcpTable.insert will create the checkbox
        tree.insert(
            "",
            "end",
            text=label,             # text shown in #0 column (under checkbox)
            values=(v1, v2, v3, v4, v5, v6, v7, v8)     # eight data columns
        )


def main():
    root = tk.Tk()
    root.title("Treeview + Checkbutton + Entry overlay demo")
    root.minsize(800, 100)

    # Style for checkbuttons that matches Treeview bg + selection bg
    style = ttk.Style(root)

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

    # Base style: unselected rows
    style.configure(
        "TreeviewCheckbutton.TCheckbutton",
        background=tree_bg,
        borderwidth=0,
        relief="flat",
        padding=0,
    )

    # NEW: style for checkboxes in selected rows
    style.configure(
        "TreeviewCheckbuttonSelected.TCheckbutton",
        background=tree_sel_bg,
        borderwidth=0,
        relief="flat",
        padding=0,
    )

    # (Optional) keep active/disabled backgrounds consistent
    style.map(
        "TreeviewCheckbutton.TCheckbutton",
        background=[
            ("active", tree_bg),
            ("disabled", tree_bg),
        ],
    )
    style.map(
        "TreeviewCheckbuttonSelected.TCheckbutton",
        background=[
            ("active", tree_sel_bg),
            ("disabled", tree_sel_bg),
        ],
    )

    # Main layout frame
    main_frame = ttk.Frame(root, padding=10)
    main_frame.pack(fill="both", expand=True)

    # Left & right canvases
    left_canvas = tk.Canvas(main_frame, width=200, height=200, highlightthickness=0)
    right_canvas = tk.Canvas(main_frame, width=400, height=200, highlightthickness=0)

    left_canvas.pack(side="left", fill="both", expand=True, padx=(0, 5))
    right_canvas.pack(side="right", fill="both", expand=True, padx=(5, 0))

    # --------------------------
    # Left canvas: button panel
    # --------------------------
    button_frame = ttk.Frame(left_canvas)
    ttk.Label(button_frame, text="Controls").pack(pady=(0, 10))

    # Tree will be created below so we can reference it here
    # We'll temporarily set tree to None and update after.
    # For clarity, we define a closure later.

    # Placeholder; actual command gets set after tree is defined
    add_button = ttk.Button(button_frame, text="Add 3 random rows")
    add_button.pack(pady=20)

    left_canvas.create_window(0, 0, anchor="nw", window=button_frame)

    def on_left_canvas_configure(event):
        # Make the button_frame fill the canvas
        left_canvas.itemconfigure(button_window, width=event.width, height=event.height)

    button_window = left_canvas.create_window(0, 0, anchor="nw", window=button_frame)
    left_canvas.bind("<Configure>", on_left_canvas_configure)

    # --------------------------
    # Right canvas: Treeview
    # --------------------------
    tree_frame = ttk.Frame(right_canvas)

    columns = ("id", "image_i", "image_j", "map_x", "map_y", "dx_pixels", "dy_pixels", "residual_px")

    tree = TreeviewGcpTable(
        tree_frame,
        columns=columns,
        show="tree headings",  # show tree column (#0) + headings
        selectmode="browse",
        height=8,
    )

    # Tree column (#0) acts as the "Use?" column
    tree.heading("#0", text="Enabled")
    tree.column("#0", width=60, minwidth=60, anchor="center", stretch=False)

    # Data columns
    tree.heading("id", text="ID")
    tree.heading("image_i", text="Image X")
    tree.heading("image_j", text="Image Y")
    tree.heading("map_x", text="Map X")
    tree.heading("map_y", text="Map Y")
    tree.heading("dx_pixels", text="dX (pixels)")
    tree.heading("dy_pixels", text="dY (pixels)")
    tree.heading("residual_px", text="Residual (pixels)")

    for c in columns:
        tree.column(c, anchor="center", width=80, stretch=True)

    tree.pack(fill="both", expand=True)

    tree_frame.pack(fill="both", expand=True)
    tree_window = right_canvas.create_window(0, 0, anchor="nw", window=tree_frame)

    def on_right_canvas_configure(event):
        # Make the tree_frame fill the right canvas
        right_canvas.itemconfigure(tree_window, width=event.width, height=event.height)

        # Also refresh checkbox positions (in case of resize)
        tree._refresh_all_checkbuttons()

    right_canvas.bind("<Configure>", on_right_canvas_configure)

    # Now that we have tree, wire up the button command
    add_button.configure(command=lambda: add_random_rows(tree, count=3))

    root.mainloop()


if __name__ == "__main__":
    main()
