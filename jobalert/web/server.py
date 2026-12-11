"""The local web server: started on the first visit, stops itself after a quiet period.

Only this computer can reach it (127.0.0.1), and it answers only requests addressed to it by a
local name, so a web page elsewhere can't reach it through a trick domain (DNS rebinding).
Every request for data carries a token that only a page from this server can read.
"""
import inspect
import json
import secrets
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from .app import Problem

IDLE_SECONDS = 10 * 60
LOCAL_NAMES = {"127.0.0.1", "localhost"}
MAX_BODY = 1_000_000
STATIC = Path(__file__).parent / "static"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         **{f"/{n}.js": (f"{n}.js", "text/javascript") for n in ("lib", "screens", "settings", "setup")}, "/app.css": ("app.css", "text/css"),
         "/icon.svg": ("icon.svg", "image/svg+xml"),
         "/chevron.svg": ("chevron.svg", "image/svg+xml")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

# what the page may ask for (GET) and do (POST): each is a method of web/app.py's App
READS = {"state", "github_status", "jobs", "job", "companies", "reader_prompt", "check_yourself", "activity", "minutes",
         "get_settings", "export_settings", "export_csv", "restore_points", "first_run_state"}
ACTIONS = {"sync", "check_now", "set_status", "set_note", "set_window", "company_action", "recheck", "save_settings", "pause",
           "import_settings", "check_token", "connect_github", "replace_token", "switch_to_local", "start_over",
           "send_test", "restore", "setup_save", "first_run", "finish_setup", "check_updates", "update_now", "uninstall"}


def make_handler(app, version, seen):
    token = secrets.token_hex(16)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if not self._local():
                return
            url = urlsplit(self.path)
            if url.path == "/health":
                return self._json(200, {"app": "job-alert", "version": version})
            if url.path == "/session":          # another site's page can ask, but can't read the answer
                return self._json(200, {"token": token, "version": version})
            if url.path in FILES:
                name, kind = FILES[url.path]
                return self._send(200, kind, (STATIC / name).read_bytes())
            if url.path.startswith("/api/"):
                return self._call(READS, url.path[5:], dict(parse_qsl(url.query)))
            return self._json(404, {"error": "Not found."})

        def do_POST(self):
            if not self._local():
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_BODY:
                self.close_connection = True
                return self._json(400, {"error": "Too long."})
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                body = None
            if not isinstance(body, dict):
                return self._json(400, {"error": "Not understood."})
            path = urlsplit(self.path).path
            return self._call(ACTIONS, path[5:] if path.startswith("/api/") else "", body)

        def _local(self):
            seen[0] = time.monotonic()
            if (self.headers.get("Host") or "").rsplit(":", 1)[0] in LOCAL_NAMES:
                return True
            self._json(403, {"error": "Job Alert only answers this computer."})
            return False

        def _call(self, allowed, name, args):
            if name not in allowed:
                return self._json(404, {"error": "Not found."})
            if not secrets.compare_digest((self.headers.get("X-Job-Alert-Token") or "").encode(), token.encode()):
                return self._json(403, {"error": "Reload this page."})
            method = getattr(app, name)
            try:
                inspect.signature(method).bind(**args)
            except TypeError:
                return self._json(400, {"error": "Not understood."})
            try:
                result = method(**args)
            except Problem as e:
                return self._json(422, {"error": str(e)})
            except Exception:
                traceback.print_exc(file=sys.stderr)
                return self._json(500, {"error": "Something went wrong in Job Alert. The details are in its log."})
            finally:
                seen[0] = time.monotonic()
            if isinstance(result, str):
                return self._send(200, "text/plain", result.encode("utf-8"))
            return self._json(200, result)

        def _json(self, code, data):
            self._send(code, "application/json", json.dumps(data).encode("utf-8"))

        def _send(self, code, kind, data):
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass
    return Handler


def serve(app, version, sock=None, port=0, idle_seconds=IDLE_SECONDS):
    """Serve until nothing has asked for anything for idle_seconds."""
    seen = [time.monotonic()]
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, version, seen), bind_and_activate=sock is None)
    if sock is not None:
        server.socket.close()
        server.socket = sock
        server.server_address = sock.getsockname()

    def watch():
        while time.monotonic() - seen[0] < idle_seconds:
            time.sleep(min(1, idle_seconds / 4))
        server.shutdown()
    threading.Thread(target=watch, daemon=True).start()
    server.serve_forever(poll_interval=0.2)
    server.server_close()
