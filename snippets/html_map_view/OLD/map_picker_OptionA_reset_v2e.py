import os
import time
import threading
import traceback
import socket
import json
from pathlib import Path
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
    """JS<->Python bridge for pywebview.

    IMPORTANT: Methods here are called from JS. Keep them fast and robust.
    """

    def __init__(self, conn, portal_url=None, webmap_item_id=None, agol_token=None, echo_console=False):
        self.conn = conn
        self.portal_url = portal_url
        self.webmap_item_id = webmap_item_id
        self.agol_token = agol_token
        self.echo_console = echo_console

    # ---- Token helpers (for minimal token registration patch) ----
    def get_portal_url(self):
        return self.portal_url

    def get_agol_token(self):
        return self.agol_token

    # ---- State API (for minimal patch blocks) ----
    def get_state(self):
        """Return previously saved state for this portal+webmap."""
        try:
            state = _load_state()
            key = _state_key(self.portal_url, self.webmap_item_id)
            return state.get(key) or None
        except Exception:
            return None

    def save_state(self, payload):
        """Persist state payload for this portal+webmap."""
        try:
            if not isinstance(payload, dict):
                payload = {}
            state = _load_state()
            key = _state_key(self.portal_url, self.webmap_item_id)
            current = state.get(key) or {}
            if not isinstance(current, dict):
                current = {}
            # Shallow merge
            current.update(payload)
            state[key] = current
            state["_last"] = {"key": key, "ts": time.time()}
            _save_state(state)
            return True
        except Exception:
            return False

    # ---- Back-compat with earlier HTML ----
    def get_initial_state(self, payload=None):
        return self.get_state()

    def save_client_state(self, payload=None):
        return self.save_state(payload or {})

    # ---- Window control ----
    def request_close(self):
        """Called by JS to close the picker window."""
        try:
            self.conn.send({"type": "closed"})
        except Exception:
            pass
        try:
            if webview.windows:
                webview.windows[0].destroy()
        except Exception:
            pass
        return True

    # ---- Logging / click reports ----
    def report_click(self, payload):
        try:
            self.conn.send({"type": "click", "payload": payload})
        except Exception:
            pass
        return True


    def report_load_error(self, err_obj):
        """Receive load/init errors from the JS side (WebMap/MapView/etc)."""
        try:
            self.conn.send({"type": "load_error", "payload": err_obj})
        except Exception:
            # Never crash the UI because the error pipe failed
            pass

    def report_ready(self, payload=None):
        try:
            self.conn.send({"type": "ready"})
        except Exception:
            pass
        return True

    def console_log(self, payload):
        """Optional: receive console logs from JS."""
        if not self.echo_console:
            return True
        try:
            msg = payload.get("message") if isinstance(payload, dict) else str(payload)
            print(f"[MAP] {msg}")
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
            window.events.closed += lambda: (stop_event.set(), conn.send({'type': 'closed'}))
        except Exception:
            pass


        def command_listener():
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
        webview.start(command_listener, gui="edgechromium", debug=True)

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
