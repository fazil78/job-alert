"""macOS: two launchd agents and a Dock app.

com.jobalert.check    every hour (a missed time runs once on wake), when the pending file
                      changes, and when the network changes (macOS rewrites resolv.conf).
com.jobalert.server   launchd holds the port and starts the web server on the first visit.
"""
import os
import plistlib
import subprocess
import time

CHECK, SERVER = "com.jobalert.check", "com.jobalert.server"
# macOS names a background item after the file it starts, so each job starts a small launcher
# with a proper name instead of "python".
LAUNCHERS = {CHECK: ("Job Alert", "tick"), SERVER: ("Job Alert Page", "serve")}
RESOLV = "/private/var/run/resolv.conf"
INTERVAL_SECONDS = 60 * 60       # each wake-up checks whether a check is due (the person's setting)


class MacManager:
    def __init__(self, install):
        self.install = install
        self.agents = install.home / "Library" / "LaunchAgents"
        self.app = install.home / "Applications" / "Job Alert.app"
        self._same = set()                 # jobs whose files write() found unchanged

    # ---- file contents -------------------------------------------------------------------
    def plists(self):
        i = self.install
        base = {"WorkingDirectory": str(i.base), "ProcessType": "Background",
                "EnvironmentVariables": {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"}}

        def log(name):
            return {"StandardOutPath": str(i.logs / name), "StandardErrorPath": str(i.logs / name)}
        return {
            CHECK: {**base, **log("check.log"), "Label": CHECK,
                    "ProgramArguments": [str(self.launcher(CHECK))],
                    "StartInterval": INTERVAL_SECONDS, "RunAtLoad": True, "ThrottleInterval": 60,
                    "WatchPaths": [str(i.pending), RESOLV]},
            SERVER: {**base, **log("server.log"), "Label": SERVER, "ProcessType": "Interactive",   # someone is waiting
                     "ProgramArguments": [str(self.launcher(SERVER))],
                     "Sockets": {"Listeners": {"SockNodeName": "127.0.0.1", "SockServiceName": str(i.port),
                                               "SockType": "stream", "SockFamily": "IPv4"}}},
        }

    def launcher(self, label):
        return self.install.base / "background" / LAUNCHERS[label][0]

    def _write_launchers(self):
        for label, (_, command) in LAUNCHERS.items():
            script = self.launcher(label)
            script.parent.mkdir(parents=True, exist_ok=True)
            text = f'#!/bin/sh\nexec "{self.install.python}" -m jobalert {command} --base "{self.install.base}"\n'
            if not script.exists() or script.read_text() != text:
                script.write_text(text)
                script.chmod(0o755)

    def path(self, label):
        return self.agents / f"{label}.plist"

    # ---- actions -------------------------------------------------------------------------
    def _launchctl(self, *args):
        return subprocess.run(["launchctl", *args], capture_output=True, text=True, timeout=30)

    def _domain(self):
        return f"gui/{os.getuid()}"

    def write(self):
        self.agents.mkdir(parents=True, exist_ok=True)
        self._write_launchers()
        for label, content in self.plists().items():
            data = plistlib.dumps(content)
            if self.path(label).exists() and self.path(label).read_bytes() == data:
                self._same.add(label)
            else:
                self._same.discard(label)
                self.path(label).write_bytes(data)
        self._write_app()

    def _write_app(self):
        macos = self.app / "Contents" / "MacOS"
        macos.mkdir(parents=True, exist_ok=True)
        (self.app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleName": "Job Alert", "CFBundleIdentifier": "com.jobalert.launcher",
            "CFBundleExecutable": "job-alert", "CFBundlePackageType": "APPL", "LSUIElement": True}))
        script = macos / "job-alert"
        script.write_text(f'#!/bin/sh\nexec "{self.install.python}" -m jobalert open --base "{self.install.base}"\n')
        script.chmod(0o755)

    def register(self, labels=(CHECK, SERVER)):
        """Load the agents. Raises RuntimeError in plain words if launchd refuses. An unchanged one
        that is already loaded stays: macOS shows a notification for every one that is loaded again."""
        for label in labels:
            target = f"{self._domain()}/{label}"
            if label in self._same and self._launchctl("print", target).returncode == 0:
                if label == SERVER:             # the next visit starts the new version
                    self._launchctl("kill", "SIGTERM", target)
                continue
            self._launchctl("bootout", f"{self._domain()}/{label}")
            for attempt in range(10):           # bootout finishes a moment after it returns
                r = self._launchctl("bootstrap", self._domain(), str(self.path(label)))
                if r.returncode == 0:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError(f"macOS didn't accept {label}: {r.stderr.strip()}")

    def start_check(self):
        """Run the schedule's job now. (A change to the pending file can take minutes to be noticed
        when the job ran moments ago.) Nothing happens if it is already running."""
        self._launchctl("kickstart", f"{self._domain()}/{CHECK}")

    def reregister_server(self):
        self.path(SERVER).write_bytes(plistlib.dumps(self.plists()[SERVER]))
        self._same.discard(SERVER)
        self.register((SERVER,))

    def remove(self):
        import shutil
        for label in (CHECK, SERVER):
            self._launchctl("bootout", f"{self._domain()}/{label}")
            self.path(label).unlink(missing_ok=True)
        shutil.rmtree(self.app, ignore_errors=True)

    def say(self, message):
        """A plain message box (the launcher has no window of its own)."""
        text = message.replace("\\", "\\\\").replace('"', '\\"')
        subprocess.run(["osascript", "-e", f'display dialog "{text}" with title "Job Alert" buttons {{"OK"}} default button 1'],
                       capture_output=True, timeout=300)


def activated_socket(name="Listeners"):
    """The listening socket launchd opened for us."""
    import ctypes
    import socket
    lib = ctypes.CDLL("/usr/lib/libSystem.dylib")
    fds, count = ctypes.POINTER(ctypes.c_int)(), ctypes.c_size_t()
    err = lib.launch_activate_socket(name.encode(), ctypes.byref(fds), ctypes.byref(count))
    if err or not count.value:
        return None
    sock = socket.socket(fileno=fds[0])
    lib.free(fds)
    return sock
