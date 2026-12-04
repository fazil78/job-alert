"""The local web server: started on the first visit, stops itself after a quiet period.

Only this computer can reach it (127.0.0.1), and it answers only requests addressed to it by a
local name, so a web page elsewhere can't reach it through a trick domain (DNS rebinding).
"""
import html
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

IDLE_SECONDS = 10 * 60
LOCAL_NAMES = {"127.0.0.1", "localhost"}


def update_note(updates, token):
    """The line about updates at the top of the page, and whether the page should refresh itself."""
    if updates is None:
        return "", False
    state = updates.state()
    if state.get("state") == "running":
        return f"<p role=status><b>Updating.</b> {html.escape(state.get('message', ''))}. This page refreshes by itself.</p>", True
    note = f"<p role=alert>{html.escape(state.get('message', ''))}</p>" if state.get("state") == "failed" else ""
    version = updates.available()
    if version:
        label = "Try again" if note else "Update now"
        note += (f"<form method=post action=/update><input type=hidden name=token value={token}>"
                 f"<p><b>Update available:</b> version {html.escape(version)}. Your jobs and settings are kept. "
                 f"<button>{label}</button></p></form>")
    return note, False


def status_page(store, version, updates=None, token=""):
    note, refresh = update_note(updates, token)
    reload = "<meta http-equiv=refresh content=5>" if refresh else ""
    runs = store.runs.get()
    last = runs["history"][-1] if runs["history"] else None
    rows = sorted((r for _, _, r in store.jobs.all() if r.get("matched") and not r.get("closed") and not r.get("low_score")),
                  key=lambda r: r.get("score", 0), reverse=True)[:50]

    def link(r):
        url = r.get("url", "")
        title = html.escape(r.get("title", ""))
        return f'<a href="{html.escape(url, quote=True)}" rel="noreferrer">{title}</a>' if url.startswith("https://") else title
    items = "".join(f"<li><b>{html.escape(r.get('fit_label', ''))}</b> {link(r)}<br><small>"
                    f"{html.escape(r.get('fit_reason', ''))}</small></li>" for r in rows)
    when = f"Last check: {html.escape(last['at'])}, {last.get('new', 0)} new" if last else "No check has run yet"
    return (f"<!doctype html><meta charset=utf-8><title>Job Alert</title>{reload}<body style='font:16px system-ui;max-width:760px;"
            f"margin:2rem auto;padding:0 1rem'><h1>Job Alert</h1>{note}<p>{when}.</p><ol>{items}</ol>"
            f"<p><small>Version {html.escape(version)}</small></p>")


def make_handler(store, version, seen, updates=None):
    token = secrets.token_hex(16)      # only a page this server wrote can press the button

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen[0] = time.monotonic()
            if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL_NAMES:
                return self._send(403, "text/plain", "Job Alert only answers this computer.")
            if self.path == "/health":
                return self._send(200, "application/json", json.dumps({"app": "job-alert", "version": version}))
            if self.path == "/":
                return self._send(200, "text/html", status_page(store, version, updates, token))
            return self._send(404, "text/plain", "Not found.")

        def do_POST(self):
            seen[0] = time.monotonic()
            if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL_NAMES:
                return self._send(403, "text/plain", "Job Alert only answers this computer.")
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= 1000:
                return self._send(400, "text/plain", "Too long.")
            given = parse_qs(self.rfile.read(length).decode("utf-8", "replace")).get("token", [""])[0]
            if self.path != "/update" or updates is None:
                return self._send(404, "text/plain", "Not found.")
            if not secrets.compare_digest(given.encode(), token.encode()):
                return self._send(403, "text/plain", "Open Job Alert again and press the button there.")
            updates.start()
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _send(self, code, kind, body):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass
    return Handler


def serve(store, version, sock=None, port=0, idle_seconds=IDLE_SECONDS, updates=None):
    """Serve until nothing has asked for anything for idle_seconds."""
    seen = [time.monotonic()]
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store, version, seen, updates), bind_and_activate=sock is None)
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
