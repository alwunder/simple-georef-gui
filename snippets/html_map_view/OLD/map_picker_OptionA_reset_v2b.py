import os
import time
import threading
import traceback
import socket
import json
from pathlib import Path
from typing import Optional, Any, Dict
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlencode, quote
import webview


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_local_server(serve_dir: str):
    """
    Serve the folder containing map.html over http://127.0.0.1:<port>/
    """
    port = _find_free_port()

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=serve_dir, **kwargs)

        # optional: quiet logs
        def log_message(self, format, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)

    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port



# ---- Simple persistence for window/map state (stored next to this script) ----
_STATE_PATH = Path(__file__).with_name("map_picker_state.json")

def _load_state() -> dict:
    try:
        if _STATE_PATH.exists():
            return json.loads(_STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}

def _save_state(state: dict) -> None:
    try:
        _STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except Exception:
        pass

def _state_key(portal_url: str, webmap_item_id: str) -> str:
    return f"{(portal_url or '').strip().lower()}|{(webmap_item_id or '').strip()}"


class Bridge:
    def __init__(self, conn, portal_url: str, webmap_item_id: str, agol_token: str | None = None, echo_console: bool = True):
        self.conn = conn
        self.echo_console = echo_console
        self.portal_url = (portal_url or "").strip()
        self.webmap_item_id = (webmap_item_id or "").strip()
        self.agol_token = agol_token

    # --- Auth helpers (called from JS) ---
    def get_portal_url(self):
        return self.portal_url

    def get_agol_token(self):
        # Return None/"" if not available; JS will handle public content.
        return self.agol_token

    
    # --- State helpers (called from JS) ---
    def get_state(self):
        """Return persisted UI state (viewpoint/zoom/scale/window size), or None."""
        return _load_state()

    def save_state(self, payload: dict):
        """Persist UI state. Accepts a JSON-serializable dict."""
        _save_state(payload or {})
        return True

    # Back-compat with earlier JS naming (if present)
    def get_initial_state(self, _payload: Optional[dict] = None):
        return _load_state()

    def save_client_state(self, payload: dict):
        _save_state(payload or {})
        return True
def log_console(self, payload: dict):
        """
        Called from JS. Payload example:
        { level: "log"|"warn"|"error", message: "text", args: [...] }
        """
        level = payload.get("level", "log").upper()
        msg = payload.get("message", "")
        if self.echo_console:
            print(f"[MAP {level}] {msg}")

        # Optional: forward to parent so Tk can show it too
        try:
            self.conn.send({"type": "console", "level": level, "message": msg})
        except Exception:
            pass
        return True

    def report_ready(self, payload: dict):
        try:
            self.conn.send({"type": "ready", "view_sr": payload.get("view_sr")})
        except Exception:
            pass
        return True

    def report_click(self, payload: dict):
        try:
            # If the page sends nested payloads, forward them as-is (plus type)
            if isinstance(payload, dict) and ("source" in payload or "dest" in payload):
                out = {"type": "click"}
                out.update(payload)
                self.conn.send(out)
                return True

            # Otherwise keep current flat shape
            self.conn.send({
                "type": "click",
                "x": payload.get("x"),
                "y": payload.get("y"),
                "wkid": payload.get("wkid"),
                "lat": payload.get("lat"),
                "lon": payload.get("lon"),
                "view_sr": payload.get("view_sr"),
            })
        except Exception:
            pass
        return True


def get_initial_state(self, payload: Optional[dict] = None):
    """
    Called from JS after the map boots.
    Returns previously-saved state for this portal+webmap, if any.
    """
    state = _load_state()
    key = _state_key(self.portal_url, self.webmap_item_id)
    return state.get(key) or None

def save_client_state(self, payload: dict):
    """
    Called from JS (debounced) to persist window size + view state.
    """
    try:
        state = _load_state()
        key = _state_key(self.portal_url, self.webmap_item_id)
        state[key] = payload or {}
        state["_last"] = {"key": key, "ts": time.time()}
        _save_state(state)
    except Exception:
        pass
    return True

    def request_close(self):
        try:
            self.conn.send({"type": "closed"})
        except Exception:
            pass
        try:
            webview.windows[0].destroy()
        except Exception:
            pass
        return True


def run_map_picker(conn, map_html_path: str, webmap_item_id: str, portal_url: str = "https://tdec.maps.arcgis.com", agol_token: str | None = None):
    """
    Child process entrypoint.
    Runs pywebview on this process's main thread.
    Serves map.html via localhost (NOT file://) to avoid browser security/CORS issues.
    """
    httpd = None
    try:
        bridge = Bridge(conn, portal_url=portal_url, webmap_item_id=webmap_item_id, agol_token=agol_token, echo_console=False)

        stop_event = threading.Event()

        serve_dir = os.path.dirname(os.path.abspath(map_html_path))
        httpd, port = _start_local_server(serve_dir)

        # Properly encode query params (especially the portal URL)
        qs = urlencode({
            "webmap": webmap_item_id,
            "portalUrl": portal_url
        })

        page = os.path.basename(map_html_path)
        url = f"http://127.0.0.1:{port}/{page}?{qs}"


        # Restore last window size for this portal+webmap (if saved)
        saved_state = _load_state().get(_state_key(portal_url, webmap_item_id), {}) or {}
        w = int((saved_state.get("window") or {}).get("w") or 1000)
        h = int((saved_state.get("window") or {}).get("h") or 700)
        w = max(600, min(2400, w))
        h = max(500, min(1800, h))
        
        window = webview.create_window(
            title="Map Picker",
            url=url,
            js_api=bridge,
            width=w,
            height=h,
            resizable=True,
        )


        # When the user clicks the window [X], ensure the parent gets a 'closed' message.
                try:
            # If the user clicks the window [X], ensure the parent gets a 'closed' message.
            def _on_window_closed():
                try:
                    # Persist last-known window size
                    try:
                        w2, h2 = window.get_size()
                        _save_state({"window": {"w": int(w2), "h": int(h2)}})
                    except Exception:
                        pass

                    conn.send({"type": "closed"})
                finally:
                    stop_event.set()
            window.events.closed += _on_window_closed
        except Exception:
            pass

ommand_listener():
            while not stop_event.is_set():
                time.sleep(0.1)
                try:
                    if conn.poll():
                        msg = conn.recv()
                        if msg.get("type") == "command" and msg.get("name") == "close":
                            bridge.request_close()
                            return
                except Exception:
                    return

        # Turn debug=True temporarily if you want a console/devtools for troubleshooting
        webview.start(command_listener, gui="edgechromium", debug=False)

    except Exception as e:
        try:
            conn.send({"type": "error", "message": f"{e}\n{traceback.format_exc()}"})
        except Exception:
            pass
    finally:
        try:
            stop_event.set()
        except Exception:
            pass
        if httpd:
            try:
                httpd.shutdown()
            except Exception:
                pass