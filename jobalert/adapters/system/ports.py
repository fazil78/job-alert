"""Local ports: is ours answering, and which one is free."""
import json
import socket
import urllib.error
import urllib.request

HOST = "127.0.0.1"


def is_job_alert(port, timeout=30):
    """True if Job Alert's own server answers on this port (launchd/systemd start it on the first visit)."""
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/health", timeout=timeout) as r:
            return json.loads(r.read()).get("app") == "job-alert"
    except (OSError, ValueError, urllib.error.URLError):
        return False


def is_free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((HOST, port))
            return True
        except OSError:
            return False


def free_port(preferred):
    for port in range(preferred, preferred + 50):
        if is_free(port):
            return port
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]
