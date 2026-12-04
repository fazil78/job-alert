"""Linux: systemd user units and an app-menu entry.

job-alert-check.timer    every hour (Persistent: a missed time runs once after boot or wake)
job-alert-check.path     when the pending file changes, or the network changes (resolv.conf)
job-alert-server.socket  systemd holds the port and starts the web server on the first visit
"""
import os
import subprocess


class LinuxManager:
    def __init__(self, install):
        self.install = install
        self.units = install.home / ".config" / "systemd" / "user"
        self.entry = install.home / ".local" / "share" / "applications" / "job-alert.desktop"

    def files(self):
        i = self.install
        run = f'"{i.python}" -m jobalert'
        base = f'--base "{i.base}"'

        def log(name):
            return f"StandardOutput=append:{i.logs / name}\nStandardError=append:{i.logs / name}\n"
        return {
            "job-alert-check.service": f"[Unit]\nDescription=Job Alert check\n\n[Service]\nType=oneshot\n"
                                       f"ExecStart={run} tick {base}\n{log('check.log')}",
            "job-alert-check.timer": "[Unit]\nDescription=Job Alert every hour\n\n[Timer]\n"
                                     "OnCalendar=hourly\nRandomizedDelaySec=60\nPersistent=true\n\n"
                                     "[Install]\nWantedBy=timers.target\n",
            "job-alert-check.path": f"[Unit]\nDescription=Job Alert changes\n\n[Path]\nPathChanged={i.pending}\n"
                                    "PathChanged=/etc/resolv.conf\n\n[Install]\nWantedBy=default.target\n",
            "job-alert-server.socket": f"[Unit]\nDescription=Job Alert address\n\n[Socket]\n"
                                       f"ListenStream=127.0.0.1:{i.port}\n\n[Install]\nWantedBy=sockets.target\n",
            "job-alert-server.service": f"[Unit]\nDescription=Job Alert app\n\n[Service]\nKillMode=process\nExecStart={run} serve {base}\n"
                                        f"{log('server.log')}",
        }

    STARTED = ("job-alert-check.timer", "job-alert-check.path", "job-alert-server.socket")

    def _systemctl(self, *args):
        return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=30)

    def write(self):
        self.units.mkdir(parents=True, exist_ok=True)
        for name, text in self.files().items():
            (self.units / name).write_text(text)
        self.entry.parent.mkdir(parents=True, exist_ok=True)
        self.entry.write_text("[Desktop Entry]\nType=Application\nName=Job Alert\n"
                              f'Exec="{self.install.python}" -m jobalert open --base "{self.install.base}"\n'
                              "Terminal=false\nCategories=Office;\n")

    def register(self, names=STARTED):
        self._systemctl("daemon-reload")
        self._systemctl("stop", "job-alert-server.service")     # an old page blocks its address and shows the old version
        for name in names:
            r = self._systemctl("enable", "--now", name)
            if r.returncode:
                raise RuntimeError(f"systemd didn't accept {name}: {r.stderr.strip()}")

    def start_check(self):
        self._systemctl("start", "--no-block", "job-alert-check.service")

    def reregister_server(self):
        self._systemctl("stop", "job-alert-server.socket", "job-alert-server.service")
        self.write()
        self.register(("job-alert-server.socket",))

    def remove(self):
        self._systemctl("disable", "--now", *self.STARTED)
        self._systemctl("stop", "job-alert-server.service", "job-alert-check.service")    # they outlive their triggers
        for name in self.files():
            (self.units / name).unlink(missing_ok=True)
        self.entry.unlink(missing_ok=True)
        self._systemctl("daemon-reload")

    def say(self, message):
        for cmd in (["zenity", "--info", "--title=Job Alert", f"--text={message}"], ["notify-send", "Job Alert", message]):
            try:
                if subprocess.run(cmd, capture_output=True, timeout=300).returncode == 0:
                    return
            except OSError:
                continue
        print(message)


def activated_socket():
    """The listening socket systemd opened for us."""
    import socket
    if os.environ.get("LISTEN_PID") != str(os.getpid()) or int(os.environ.get("LISTEN_FDS", "0")) < 1:
        return None
    return socket.socket(fileno=3)
