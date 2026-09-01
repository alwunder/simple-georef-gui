import os
import time
import threading
import socket
import json
import datetime as dt
import importlib.metadata
import logging
import platform
import re
import sys
import tempfile
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlencode

from .georef_resources import package_resource_path, user_data_path


_SECRET_NAMES = (
    "access_token",
    "refresh_token",
    "token",
    "password",
    "client_secret",
    "authorization",
)


def redact_diagnostic_text(value: object) -> str:
    """Remove common credential forms from Map Picker diagnostics."""

    text = str(value)
    text = re.sub(r"(?i)(https?://)([^/@\s:]+):([^/@\s]+)@", r"\1***:***@", text)
    names = "|".join(re.escape(name) for name in _SECRET_NAMES)
    text = re.sub(
        rf"(?i)([?&](?:{names})=)[^&\s]+",
        lambda match: f"{match.group(1)}***",
        text,
    )
    text = re.sub(r"(?i)(authorization\s*:\s*bearer\s+)[^\s]+", r"\1***", text)
    text = re.sub(
        rf"(?i)(['\"]?(?:{names})['\"]?\s*[:=]\s*['\"]?)[^'\",\s}}&]+",
        lambda match: f"{match.group(1)}***",
        text,
    )
    return text


class _RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact_diagnostic_text(super().format(record))


def create_map_picker_log_path() -> Path:
    """Reserve a per-run Map Picker log path in the existing user log area."""

    local_app_data = os.environ.get("LOCALAPPDATA")
    candidates = []
    if local_app_data:
        candidates.append(Path(local_app_data) / "SimpleGeorefGUI" / "logs")
    candidates.append(Path(tempfile.gettempdir()) / "SimpleGeorefGUI" / "logs")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    last_error = None
    for directory in candidates:
        try:
            directory.mkdir(parents=True, exist_ok=True)
            log_path = directory / f"map-picker-{stamp}-{os.getpid()}.log"
            log_path.touch(exist_ok=False)
            return log_path
        except OSError as exc:
            last_error = exc
    raise OSError(f"Map Picker diagnostic log could not be created: {last_error}")


def _configure_map_picker_logger(log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(
        _RedactingFormatter("%(asctime)s %(levelname)s %(message)s")
    )
    logger = logging.getLogger(f"simple_georef_map_picker.{os.getpid()}")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    return logger


def map_picker_runtime_metadata() -> dict:
    """Return non-secret runtime versions useful for backend failure diagnosis."""

    packages = {}
    for distribution in (
        "pywebview",
        "pythonnet",
        "clr_loader",
        "proxy_tools",
        "bottle",
        "typing_extensions",
    ):
        try:
            packages[distribution] = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            packages[distribution] = None
    return {
        "python_executable": sys.executable,
        "python_version": platform.python_version(),
        "packages": packages,
    }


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

# ---- Simple persistence for window/map state ----
_STATE_PATH = user_data_path("georef_map_picker_state.json")
_LEGACY_STATE_PATHS = (
    package_resource_path("georef_map_picker_state.json"),
    package_resource_path("map_picker_state.json"),
)

def _load_state() -> dict:
    try:
        if _STATE_PATH.exists():
            return json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        for legacy_path in _LEGACY_STATE_PATHS:
            if legacy_path.exists():
                state = json.loads(legacy_path.read_text(encoding="utf-8"))
                _save_state(state)
                return state
    except Exception:
        pass
    return {}

def _save_state(state: dict) -> None:
    try:
        _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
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

    def get_initial_state(self, payload: dict | None = None):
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
        import webview

        try:
            self.conn.send({"type": "closed"})
        except Exception:
            pass
        try:
            webview.windows[0].destroy()
        except Exception:
            pass
        return True


def run_map_picker(
    conn,
    map_html_path: str,
    webmap_item_id: str,
    portal_url: str = "https://tdec.maps.arcgis.com",
    agol_token: str | None = None,
    diagnostic_log_path: str | None = None,
):
    """
    Child process entrypoint.
    Runs pywebview on this process's main thread.
    Serves map.html via localhost (NOT file://) to avoid browser security/CORS issues.
    """
    httpd = None
    stop_event = threading.Event()
    logger = None
    log_path = Path(diagnostic_log_path) if diagnostic_log_path else create_map_picker_log_path()
    try:
        logger = _configure_map_picker_logger(log_path)
        logger.info("Starting Map Picker child process.")
        logger.info("Runtime metadata: %s", json.dumps(map_picker_runtime_metadata(), sort_keys=True))
        import webview

        bridge = Bridge(conn, portal_url=portal_url, webmap_item_id=webmap_item_id, agol_token=agol_token, echo_console=False)

        serve_dir = os.path.dirname(os.path.abspath(map_html_path))
        httpd, port = _start_local_server(serve_dir)
        logger.info("Local map server started on 127.0.0.1:%s", port)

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
            def on_window_closed():
                stop_event.set()
                try:
                    conn.send({"type": "closed"})
                except Exception:
                    pass

            window.events.closed += on_window_closed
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
        webview.start(command_listener, gui="edgechromium", debug=False)
        logger.info("EdgeChromium event loop exited normally.")

    except Exception as e:
        error_summary = f"{type(e).__name__}: {e}"
        if logger:
            logger.exception("Map Picker child process failed: %s", error_summary)
        try:
            conn.send(
                {
                    "type": "error",
                    "message": redact_diagnostic_text(error_summary),
                    "log_path": str(log_path),
                }
            )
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
        if logger:
            logger.info("Map Picker child cleanup complete.")
