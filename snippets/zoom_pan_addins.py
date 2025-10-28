import tkinter as tk

# -------------------------------------------------------
# ZoomShortcutsAddIn (insert this before ZoomPanCanvas)
# -------------------------------------------------------
class ZoomShortcutsAddIn:
    """Optional keyboard + mouse enhancements and status updates for ZoomPanCanvas."""
    def enable_zoom_shortcuts(self, app_ref=None, status_label=None):
        self.app_ref = app_ref
        self.status_label = status_label
        # Mouse wheel fine zoom / pan
        self.canvas.bind('<MouseWheel>', self._wheel_extended)
        self.canvas.bind('<Button-4>', self._wheel_extended)  # Linux
        self.canvas.bind('<Button-5>', self._wheel_extended)
        # Spacebar temp pan
        self.canvas.bind('<space>', self._spacebar_down)
        self.canvas.bind('<KeyRelease-space>', self._spacebar_up)
        # Fit / Reset
        self.canvas.bind_all('<Control-0>', self._fit_to_window)
        self.canvas.bind_all('<Control-1>', self._reset_zoom)
        # Context menu
        self.canvas.bind('<Button-3>', self._show_context_menu)
        # Update status automatically
        self.canvas.bind('<Configure>', self._update_status_label)
        self.canvas.bind('<ButtonRelease-1>', self._update_status_label)
        self.canvas.bind('<ButtonRelease-2>', self._update_status_label)
        self.canvas.bind('<ButtonRelease-3>', self._update_status_label)
        self.canvas.bind('<MouseWheel>', self._update_status_label)
        self._update_status_label()
        
    # --- wheel + keyboard handlers ---
    def _wheel_extended(self, event):
        if event.state & 0x0001:  # Shift = horizontal pan
            self.canvas.xview_scroll(-1 * int(event.delta / 120), 'units')
            self._update_status_label()
            return
        fine = (event.state & 0x4) != 0  # Ctrl = fine zoom
        delta = event.delta if event.delta else (120 if event.num == 4 else -120)
        factor = (1.0015 ** delta) if fine else (1.1 ** (delta / 120))
        if hasattr(self, "_ZoomPanCanvas__wheel"):
            self._ZoomPanCanvas__wheel(event)
        self._update_status_label()
        
    def _spacebar_down(self, event):
        self.canvas.bind('<ButtonPress-1>', self.__move_from)
        self.canvas.bind('<B1-Motion>', self.__move_to)
        self.canvas.config(cursor='fleur')
        
    def _spacebar_up(self, event):
        self.canvas.unbind('<ButtonPress-1>')
        self.canvas.unbind('<B1-Motion>')
        self.canvas.config(cursor='')
        if hasattr(self, "app_ref") and self.app_ref and hasattr(self.app_ref, "_on_left_click"):
            self.canvas.bind('<Button-1>', self.app_ref._on_left_click)
        self._update_status_label()
        
    def _fit_to_window(self, event=None):
        if self.app_ref and hasattr(self.app_ref, "zoom_full_extent"):
            self.app_ref.zoom_full_extent()
        self._update_status_label()
        
    def _reset_zoom(self, event=None):
        self.imscale = 1.0
        if hasattr(self, "_ZoomPanCanvas__show_image"):
            self._ZoomPanCanvas__show_image()
        self._update_status_label()
        
    def _show_context_menu(self, event):
        menu = tk.Menu(self.canvas, tearoff=0)
        if self.app_ref and hasattr(self.app_ref, "zoom_full_extent"):
            menu.add_command(label="Zoom to Full Extent", command=self.app_ref.zoom_full_extent)
        menu.add_command(label="Reset Zoom (100%)", command=self._reset_zoom)
        menu.tk_popup(event.x_root, event.y_root)
        self._update_status_label()
        
    def _update_status_label(self, event=None):
        zoom_percent = round(self.imscale * 100, 1) if hasattr(self, "imscale") else 100.0
        x0 = self.canvas.canvasx(0)
        y0 = self.canvas.canvasy(0)
        x1 = self.canvas.canvasx(self.canvas.winfo_width())
        y1 = self.canvas.canvasy(self.canvas.winfo_height())
        msg = f"Zoom: {zoom_percent:.1f}% | Viewport: {int(x1-x0)}×{int(y1-y0)} | Origin: ({int(x0)}, {int(y0)})"
        if self.app_ref and hasattr(self.app_ref, "update_info_label"):
            try:
                self.app_ref.update_info_label(msg)
                return
            except Exception:
                pass
        if self.status_label:
            self.status_label.config(text=msg)