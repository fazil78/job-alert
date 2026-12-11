"""Phase 3: schedule files, the tick, the web server, the launcher, install and uninstall.

Nothing here registers anything with the real computer: folders are temporary and the
schedule manager is faked."""
import json
import plistlib
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.storage import Store  # noqa: E402
from jobalert.adapters.system import Install, ports  # noqa: E402
from jobalert.adapters.system.linux import LinuxManager  # noqa: E402
from jobalert.adapters.system.lock import single_run  # noqa: E402
from jobalert.adapters.system.mac import CHECK, SERVER, MacManager  # noqa: E402
from jobalert.app import background, local  # noqa: E402
from jobalert.web.app import App  # noqa: E402
from jobalert.web.server import serve  # noqa: E402

NOW = "2026-12-04T13:00:00Z"


class FakeManager:
    def __init__(self, on_register=lambda: None):
        self.calls, self.said, self.on_register = [], [], on_register

    def write(self): self.calls.append("write")                      # noqa: E704
    def register(self): self.calls.append("register")                # noqa: E704
    def remove(self): self.calls.append("remove")                    # noqa: E704
    def say(self, m): self.said.append(m)                            # noqa: E704

    def reregister_server(self):
        self.calls.append("reregister")
        self.on_register()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.home = Path(self.tmp.name)
        self.install = Install(self.home / "Job Alert base", home=self.home)
        self.install.make_folders()

    def tearDown(self):
        self.tmp.cleanup()

    def store(self, **app):
        s = Store(self.install.data)
        s.settings.save(s.settings.get().changed("filters", titles=["ux designer"]).changed("app", **app))
        return s


class ScheduleFilesTest(Base):
    def test_mac_files(self):
        m = MacManager(self.install)
        m.write()
        check = plistlib.loads(m.path(CHECK).read_bytes())
        self.assertEqual(check["StartInterval"], 3600)
        self.assertIn(str(self.install.pending), check["WatchPaths"])
        self.assertIn("/private/var/run/resolv.conf", check["WatchPaths"])
        server = plistlib.loads(m.path(SERVER).read_bytes())
        self.assertEqual(server["Sockets"]["Listeners"]["SockNodeName"], "127.0.0.1")     # this computer only
        self.assertEqual(server["Sockets"]["Listeners"]["SockServiceName"], str(self.install.port))
        self.assertTrue((m.app / "Contents" / "MacOS" / "job-alert").stat().st_mode & 0o100)
        self.assertEqual([Path(check["ProgramArguments"][0]).name, Path(server["ProgramArguments"][0]).name],
                         ["Job Alert", "Job Alert Page"])                                  # the names macOS shows
        for plist, command in ((check, "tick"), (server, "serve")):
            script = Path(plist["ProgramArguments"][0])
            self.assertTrue(script.stat().st_mode & 0o100)
            self.assertIn(f'-m jobalert {command} --base "{self.install.base}"', script.read_text())
        if sys.platform == "darwin":
            for label in (CHECK, SERVER):
                subprocess.run(["plutil", "-lint", str(m.path(label))], check=True, capture_output=True)

    def test_mac_update_leaves_unchanged_jobs_registered(self):
        def calls_of(m):
            calls = []
            m._launchctl = lambda *args: calls.append(args[0]) or SimpleNamespace(returncode=0)
            m.write()
            m.register()
            return calls
        self.assertEqual(calls_of(MacManager(self.install)), ["bootout", "bootstrap"] * 2)       # first install
        self.assertEqual(calls_of(MacManager(self.install)), ["print", "print", "kill"])         # an update
        self.install.save(port=self.install.port + 1)                                            # only the page moved
        self.assertEqual(calls_of(MacManager(self.install)), ["print", "bootout", "bootstrap"])

    def test_linux_registering_stops_an_old_page_first(self):
        m, calls = LinuxManager(self.install), []
        m._systemctl = lambda *args: calls.append(args) or SimpleNamespace(returncode=0)
        m.register()
        stop = calls.index(("stop", "job-alert-server.service"))
        self.assertLess(stop, calls.index(("enable", "--now", "job-alert-server.socket")))

    def test_linux_removal_stops_what_is_running(self):
        m, calls = LinuxManager(self.install), []
        m._systemctl = lambda *args: calls.append(args)
        m.remove()
        self.assertIn(("stop", "job-alert-server.service", "job-alert-check.service"), calls)

    def test_linux_files(self):
        files = LinuxManager(self.install).files()
        self.assertIn("Persistent=true", files["job-alert-check.timer"])
        self.assertIn(f"PathChanged={self.install.pending}", files["job-alert-check.path"])
        self.assertIn(f"ListenStream=127.0.0.1:{self.install.port}", files["job-alert-server.socket"])
        self.assertIn(f'"{self.install.python}" -m jobalert tick', files["job-alert-check.service"])
        self.assertIn(f"append:{self.install.logs / 'check.log'}", files["job-alert-check.service"])


class TickTest(Base):
    def run_tick(self, store, now=NOW, **kw):
        self.ran = []

        def run(services, where, remote, progress):
            self.ran.append(where)
            return SimpleNamespace(ran=True, reason="", report=SimpleNamespace(summary=lambda: {"new": 1}))
        return local.tick(self.install, now=now, run=run, services=SimpleNamespace(store=store), **kw)

    def test_runs_only_when_due(self):
        s = self.store()
        self.assertIn("check", self.run_tick(s))
        self.assertEqual(self.ran, ["laptop"])
        s.runs.record("laptop", {"status": "ok"}, at="2026-12-04T12:00:00Z")      # an hour ago
        self.assertEqual(self.run_tick(s), "nothing to do")
        s.runs.record("laptop", {"status": "ok"}, at="2026-12-04T11:05:00Z")
        self.assertIn("check", self.run_tick(s))                                  # 1 h 55: due, within the slack

    def test_check_now_runs_once_before_its_due(self):
        s = self.store()
        s.runs.record("laptop", {"status": "ok"}, at="2026-12-04T12:30:00Z")
        background.ask_for_check(self.install)
        self.assertTrue(background.progress(self.install, "check")["waiting"])
        seen = []

        def run(services, where, remote, progress, soon=False):
            seen.append(soon)
            return SimpleNamespace(ran=False, reason="laptop:b ran")
        go = lambda: local.tick(self.install, now=NOW, run=run, services=SimpleNamespace(store=s))     # noqa: E731
        self.assertEqual((go(), go()), ("no check: laptop:b ran", "nothing to do"))
        self.assertEqual(seen, [True])
        p = background.progress(self.install, "check")
        self.assertEqual((p["running"], p["reason"]), (False, "laptop:b ran"))
        (self.install.base / "check-now").write_text("2026-01-01T00:00:00Z")        # old and unanswered: dropped
        self.assertEqual(go(), "nothing to do")

    def test_offline_run_does_not_count_as_a_check(self):
        s = self.store()
        s.runs.record("laptop", {"status": "ok"}, at="2026-12-04T05:00:00Z")
        s.runs.record("laptop", {"status": "offline"}, at="2026-12-04T12:55:00Z")
        self.assertEqual(s.runs.get()["last_laptop"], "2026-12-04T05:00:00Z")
        self.assertIn("check", self.run_tick(s))                                  # the network is back: try again now

    def test_change_between_checks_is_synced(self):
        s = self.store(storage="github", github_repo="me/data")
        s.runs.record("laptop", {"status": "ok"}, at="2026-12-04T12:30:00Z")
        with mock.patch.object(local, "sync", lambda remote: SimpleNamespace(status="ok")):
            self.assertEqual(self.run_tick(s, remote=object()), "sync: ok")

    def test_not_set_up_and_already_running(self):
        self.assertEqual(self.run_tick(Store(self.install.data)), "not set up yet")
        with single_run(self.install.base / "check.lock") as mine:
            self.assertTrue(mine)
            self.assertEqual(self.run_tick(self.store()), "another check is running")


class ServerTest(Base):
    def start(self, idle=30):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        sock.listen(5)                                  # what launchd / systemd hands over
        port = sock.getsockname()[1]
        t = threading.Thread(target=serve, args=(App(self.install), "9.9"), kwargs={"sock": sock, "idle_seconds": idle}, daemon=True)
        t.start()
        return port, t

    def get(self, port, path="/", host=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Host": host} if host else {})
        return urllib.request.urlopen(req, timeout=5).read().decode()

    def test_health_page_and_idle_exit(self):
        port, t = self.start(idle=1.5)
        self.assertEqual(json.loads(self.get(port, "/health")), {"app": "job-alert", "version": "9.9"})
        self.assertIn("app.js", self.get(port))
        t.join(6)
        self.assertFalse(t.is_alive())

    def test_refuses_other_host_names(self):
        port, _ = self.start()
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get(port, host="evil.example")
        self.assertEqual(e.exception.code, 403)


class LauncherTest(Base):
    def test_opens_when_answering(self):
        opened = []
        with mock.patch.object(ports, "is_job_alert", lambda *a, **k: True):
            self.assertEqual(local.open_app(self.install, FakeManager(), opened.append), "")
        self.assertEqual(opened, [f"http://127.0.0.1:{self.install.port}/"])

    def test_moves_and_says_so_when_the_port_is_taken(self):
        taken = socket.socket()
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        old = taken.getsockname()[1]
        self.install.save(port=old)
        state, opened = {"up": False}, []
        m = FakeManager(lambda: state.update(up=True))
        with mock.patch.object(ports, "is_job_alert", lambda *a, **k: state["up"]):
            msg = local.open_app(self.install, m, opened.append)
        self.assertNotEqual(self.install.port, old)
        self.assertIn(f"moved from {old} to {self.install.port}", msg)
        self.assertEqual(m.said, [msg])
        taken.close()

    def test_plain_message_when_it_cannot_start(self):
        with mock.patch.object(ports, "is_job_alert", lambda *a, **k: False):
            m, opened = FakeManager(), []
            self.assertIn("didn't answer", local.open_app(self.install, m, opened.append))
        self.assertEqual(opened, [])


class InstallerTest(unittest.TestCase):
    def commands(self, existing):
        """What install.py runs, without really installing."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("installer", Path(__file__).resolve().parent.parent / "install.py")
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(installer, "install", lambda base: "python"), \
                mock.patch.object(installer, "problems", lambda: []), \
                mock.patch.object(installer, "step", lambda message: None), \
                mock.patch.object(installer.subprocess, "run") as run, \
                mock.patch.object(sys, "argv", ["install.py", "--base", d]):
            if existing:
                (Path(d) / "install.json").write_text("{}")
            installer.main()
            return [c.args[0][3] for c in run.call_args_list]

    def test_browser_opens_only_after_the_first_install(self):
        self.assertEqual(self.commands(existing=False), ["register", "open"])
        self.assertEqual(self.commands(existing=True), ["register"])


class InstallUninstallTest(Base):
    def test_register_then_uninstall_keeps_data(self):
        m = FakeManager()
        local.register(self.install, "0.1.0", m)
        self.assertEqual(m.calls, ["write", "register"])
        self.store()
        notes = local.uninstall(self.install, manager=m)
        self.assertEqual(m.calls[-1], "remove")
        self.assertTrue((self.install.data / "settings.json").exists())
        self.assertFalse((self.install.base / "install.json").exists())
        self.assertIn("still in", notes[0])

    def test_uninstall_pauses_the_cloud_check(self):
        s = self.store(storage="github", github_repo="me/data")
        with mock.patch.object(local, "sync", lambda *a: SimpleNamespace(status="ok")):
            notes = local.uninstall(self.install, manager=FakeManager())
        self.assertTrue(s.settings.get().app.paused)
        self.assertIn("paused", notes[0])

    def test_delete_data_only_when_asked(self):
        self.store()
        local.uninstall(self.install, manager=FakeManager(), delete_data=True)
        self.assertFalse(self.install.data.exists())


if __name__ == "__main__":
    unittest.main()
