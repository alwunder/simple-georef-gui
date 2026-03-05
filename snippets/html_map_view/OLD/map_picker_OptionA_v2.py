import os
import time
import threading
import traceback
import socket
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


class Bridge:
    def __init__(self, conn, portal_url: str, agol_token: str | None = None, echo_console: bool = True):
        self.conn = conn
        self.echo_console = echo_console
        self.portal_url = (portal_url or "").strip()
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
        bridge = Bridge(conn, portal_url=portal_url, agol_token=agol_token, echo_console=False)

        serve_dir = os.path.dirname(os.path.abspath(map_html_path))
        httpd, port = _start_local_server(serve_dir)

        # Properly encode query params (especially the portal URL)
        qs = urlencode({
            "webmap": webmap_item_id,
            "portalUrl": portal_url
        })

        page = os.path.basename(map_html_path)
        url = f"http://127.0.0.1:{port}/{page}?{qs}"

        webview.create_window(
            title="Map Picker",
            url=url,
            js_api=bridge,
            width=1000,
            height=700,
            resizable=True,
        )

        def command_listener():
            while True:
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
        if httpd:
            try:
                httpd.shutdown()
            except Exception:
                pass