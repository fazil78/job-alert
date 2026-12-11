"""Tests for updates (jobalert/app/update.py, adapters/updates.py), the Update button, and refilter."""
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert import __version__  # noqa: E402
from jobalert.adapters.git_remote import GitRemote  # noqa: E402
from jobalert.adapters.storage import Store  # noqa: E402
from jobalert.adapters.system import Install  # noqa: E402
from jobalert.adapters.system.lock import single_run  # noqa: E402
from jobalert.adapters.updates import Updates, parse_version  # noqa: E402
from jobalert.app import update  # noqa: E402
from jobalert.app.refilter import refilter, tidy  # noqa: E402

NEW = "99.1.0"


def zipped(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return out.getvalue()


class FakeGitHub:
    def __init__(self, tag, body):
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                found = {"/repos/me/app/releases/latest": json.dumps({"tag_name": tag}).encode() if tag else None,
                         f"/repos/me/app/zipball/{tag}": body}.get(self.path)
                self.send_response(200 if found else 404)
                self.end_headers()
                self.wfile.write(found or b"")

            def log_message(self, *a): pass                       # noqa: E704
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.updates = Updates("me/app", f"http://127.0.0.1:{self.server.server_port}")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.install = Install(Path(self.tmp.name) / "base", home=self.tmp.name)
        self.install.make_folders()

    def tearDown(self):
        self.tmp.cleanup()


class UpdateTest(Base):
    def test_versions(self):
        self.assertGreater(parse_version("v0.10.0"), parse_version("0.9.9"))
        self.assertIsNone(parse_version("nightly"))
        self.assertIsNone(FakeGitHub(f"v{__version__}", b"").updates.newer_than(__version__))
        self.assertIsNone(FakeGitHub("", b"").updates.newer_than(__version__))      # no release yet
        self.assertIsNone(Updates("").newer_than(__version__))                      # repo not published yet

    def test_checked_every_hour_not_in_bursts(self):
        gh = FakeGitHub(f"v{NEW}", b"")
        update.check_for_update(self.install, gh.updates, now="2026-12-04T01:00:00Z")
        self.assertEqual(update.available(self.install), NEW)
        none = mock.Mock()
        none.newer_than.return_value = None
        update.check_for_update(self.install, none, now="2026-12-04T01:10:00Z")      # e.g. woke twice
        none.newer_than.assert_not_called()
        update.check_for_update(self.install, none, now="2026-12-04T02:00:00Z")      # the next hourly wake-up
        none.newer_than.assert_called_once()

    def test_check_for_updates_button_looks_now(self):
        update.check_for_update(self.install, FakeGitHub(f"v{__version__}", b"").updates, now="2026-12-04T01:00:00Z")
        self.assertEqual(update.available(self.install), "")
        gh = FakeGitHub(f"v{NEW}", b"")                    # released an hour later: the daily look would wait
        self.assertTrue(update.check_for_update(self.install, gh.updates, now="2026-12-04T02:00:00Z", every_hours=0))
        self.assertEqual(update.available(self.install), NEW)
        offline = mock.Mock()
        offline.newer_than.side_effect = OSError("offline")
        self.assertFalse(update.check_for_update(self.install, offline, every_hours=0))
        self.assertEqual(update.available(self.install), NEW)       # what was known is kept

    def test_update_runs_the_new_installer(self):
        gh, calls = FakeGitHub(f"v{NEW}", zipped({"app-1/install.py": "x"})), []
        msg = update.run_update(self.install, gh.updates, lambda src, base: calls.append((src / "install.py").read_text()))
        self.assertEqual((msg, calls), (f"Updated to version {NEW}.", ["x"]))
        self.assertEqual(update.state(self.install)["state"], "")

    def test_failed_update_says_so(self):
        for body in (b"not a zip", zipped({"../evil.py": "x"}), zipped({"app/readme": "x"})):
            msg = update.run_update(self.install, FakeGitHub(f"v{NEW}", body).updates, lambda *a: self.fail("installed"))
            self.assertIn("still have version", msg)
            self.assertEqual(update.state(self.install)["state"], "failed")
        self.assertFalse((self.install.base / "evil.py").exists())

    def test_waits_for_a_check(self):
        gh = FakeGitHub(f"v{NEW}", zipped({"a/install.py": "x"}))
        with single_run(self.install.base / "check.lock"):
            msg = update.run_update(self.install, gh.updates, lambda *a: self.fail("installed"), wait=0)
        self.assertIn("a check was still running", msg)

    def test_a_dead_update_can_be_retried(self):
        self.install.save(update={"state": "running", "at": "2026-12-04T01:00:00Z"})
        self.assertEqual(update.state(self.install, "2026-12-04T01:30:00Z")["state"], "running")
        self.assertEqual(update.state(self.install, "2026-12-04T05:00:00Z")["state"], "failed")


class WorkflowTest(Base):
    def setUp(self):
        super().setUp()
        self.bare = Path(self.tmp.name) / "repo.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.bare)], check=True)
        s = Store(self.install.data)
        s.settings.save(s.settings.get().changed("app", storage="github", github_repo="me/data"))
        self.remote = GitRemote(self.install.data, url=str(self.bare))
        self.remote.init()
        f = self.install.data / ".github" / "workflows" / "cloud-check.yml"
        f.parent.mkdir(parents=True)
        f.write_text("old")
        self.remote.commit_all("start")
        self.remote.push()
        self.file = f
        t = Path(self.tmp.name) / "template" / ".github" / "workflows"
        t.mkdir(parents=True)
        (t / "cloud-check.yml").write_text("new")
        self.template = t.parent.parent

    def test_replaced_in_the_repo(self):
        self.assertEqual(update.replace_workflows(self.install, self.template, remote=self.remote), "ok")
        shown = subprocess.run(["git", "-C", str(self.bare), "show", "main:.github/workflows/cloud-check.yml"],
                               capture_output=True, text=True).stdout
        self.assertEqual(shown, "new")

    def test_undo_keeps_an_edit_saved_meanwhile(self):
        (self.install.data / "run_claim.json").write_text("{}")
        self.remote.commit_all("claim", paths=["run_claim.json"])
        Store(self.install.data).notes.set("acme:1", "typed just now")
        self.remote.undo_last_commit()
        self.assertEqual(Store(self.install.data).notes.get("acme:1"), "typed just now")
        self.assertFalse((self.install.data / "run_claim.json").exists())

    def test_refused_push_leaves_everything_as_it_was(self):
        from jobalert.adapters.git_remote import PushResult
        real = self.remote.push
        with mock.patch.object(self.remote, "push", side_effect=[real(), PushResult("failed", "no workflow permission")]):
            msg = update.replace_workflows(self.install, self.template, remote=self.remote)
        self.assertIn("no workflow permission", msg)
        self.assertEqual(self.file.read_text(), "old")
        self.assertFalse(self.remote.commit_all("x"))                # nothing left over


class RefilterTest(unittest.TestCase):
    def test_tidy_cleans_html_and_adds_missing_labels(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(d)
            s.settings.save(s.settings.get().changed("scoring", fit_words=["payments"]))
            s.jobs.save("Acme", {"1": {"matched": True, "title": "Designer", "first_seen": "2020-01-01T00:00:00Z", "score": 9},
                                 "2": {"matched": True, "title": "Designer", "first_seen": "2020-01-01T00:00:00Z",
                                       "fit_label": "Good fit", "score": 7}})
            s.descriptions.save("Acme", "1", "<ul><li>payments &amp; more</li><li>B2B</li></ul>")
            s.descriptions.save("Acme", "2", "Needs <5 years & a > b. AT&amp;T")
            self.assertEqual(tidy(s), (1, 1))
            self.assertEqual(s.descriptions.get("Acme", "1"), "payments & more\nB2B")
            self.assertEqual(s.descriptions.get("Acme", "2"), "Needs <5 years & a > b. AT&amp;T")
            r = s.jobs.of_company("Acme")
            self.assertEqual([r["1"]["fit_label"], r["2"]["score"]], ["Fair fit", 7])
            self.assertEqual(tidy(s), (0, 0))

    def test_hides_untouched_jobs_and_brings_them_back(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(d)
            s.settings.save(s.settings.get().changed("filters", titles=["product designer"]))
            def rec(place): return {"matched": True, "title": "Product Designer", "locations": [place], "first_seen": "x"}   # noqa: E704
            s.jobs.save("Acme", {"1": rec("Xiamen China"), "2": rec("Xiamen China"), "3": rec("Austin, TX"),
                                 "4": {"title": "Cook", "first_seen": "x"}})
            s.statuses.set("acme:2", "Saved")
            self.assertEqual(refilter(s), (1, 0))
            r = s.jobs.of_company("Acme")
            self.assertEqual([r[j].get("matched") for j in "1234"], [False, True, True, None])
            self.assertEqual(r["1"]["hidden_reason"], "outside your locations")
            self.assertEqual(refilter(s), (0, 0))
            s.jobs.update("Acme", {"1": {"locations": ["Austin, TX"]}})
            self.assertEqual(refilter(s), (0, 1))


if __name__ == "__main__":
    unittest.main()
