"""Alerts, the email workflow's notify script, and whole scheduled runs (no network, no GitHub)."""
import dataclasses
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_check_run import FakeCatalog, FakeConnectivity, FakeSource, job  # noqa: E402
from jobalert.adapters.git_remote import GitRemote  # noqa: E402
from jobalert.adapters.storage import Store  # noqa: E402
from jobalert.app.alerts import alert_from_report  # noqa: E402
from jobalert.app.bootstrap import Services  # noqa: E402
from jobalert.app.check_run import RunReport  # noqa: E402
from jobalert.app.scheduled import scheduled_run  # noqa: E402
from jobalert.domain import Job, ScoredJob  # noqa: E402
from jobalert.app import check_run as _check_run  # noqa: E402

_check_run.RETRY_PAUSE = 0      # no waiting before the second try

spec = importlib.util.spec_from_file_location("notify", ROOT / "template" / ".github" / "scripts" / "notify.py")
notify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notify)

AT = "2026-11-30T10:00:00Z"


def report(n=20, low=2, where="laptop"):
    r = RunReport(started=AT, where=where)
    r.new_matches = [ScoredJob(Job("Acme", str(i), f"Product Designer {i}", f"https://x/{i}", ("Austin, TX",)), 20 - i, False,
                               label="Strong fit", reason="Matches payments")
                     for i in range(n)]
    r.low_score = [ScoredJob(Job("Acme", f"l{i}", "Designer", "u"), 1, True) for i in range(low)]
    r.broken = ["Beta"]
    return r


class AlertTest(unittest.TestCase):
    def test_alert_has_top_15_and_counts(self):
        a = alert_from_report(report())
        self.assertEqual(a["id"], "20261130T100000Z-laptop")
        self.assertEqual((len(a["top"]), a["new_count"], a["low_score_count"]), (15, 20, 2))
        self.assertEqual(a["broken"], ["Beta"])

    def test_only_recently_posted_jobs_are_emailed(self):
        r = report(4, 0)
        posted = ["2026-11-29", "Posted 30+ Days Ago", "2026-10-01", ""]       # recent, old, old, no date
        r.new_matches = [ScoredJob(dataclasses.replace(s.job, posted=p), s.score, False, label=s.label, reason=s.reason)
                         for s, p in zip(r.new_matches, posted)]
        a = alert_from_report(r, email_days=7)
        self.assertEqual([j["title"] for j in a["top"]], ["Product Designer 0", "Product Designer 3"])
        self.assertEqual([j["posted"] for j in a["top"]], ["29 Nov", "Not shown"])
        self.assertEqual((a["new_count"], a["older_count"]), (2, 2))
        self.assertIn("2 more were posted over 7 days ago", notify.issue_body(a, "me"))
        self.assertEqual(alert_from_report(r, email_days=0)["new_count"], 4)
        r.new_matches = r.new_matches[1:3]
        self.assertIsNone(alert_from_report(r, email_days=7))           # only old jobs: no email

    def test_alerts_from_older_versions_still_read(self):
        a = alert_from_report(report(1, 0))
        for j in a["top"]:
            j.pop("posted"), j.pop("found")
        self.assertIn("| Fit | Job | Company | Location | Why |", notify.issue_body(a, "me"))

    def test_nothing_new_no_alert(self):
        self.assertIsNone(alert_from_report(report(0, 0)))


class FakeGitHub:
    def __init__(self):
        self.issues = []

    def __call__(self, method, path, body=None):
        if method == "GET":
            return [i for i in self.issues]
        self.issues.append(body)
        return body


class NotifyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        run = lambda *a: subprocess.run(["git", *a], cwd=self.repo, check=True, capture_output=True)  # noqa: E731
        run("init", "-q", "-b", "main")
        run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "start")
        self.before = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True).stdout.strip()
        (self.repo / "alerts").mkdir()
        (self.repo / "alerts" / "a1.json").write_text(json.dumps(alert_from_report(report())))
        run("add", "-A")
        run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "alert")
        self.after = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True).stdout.strip()
        self.env = mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "me/data", "GITHUB_REPOSITORY_OWNER": "me",
                                                "GITHUB_TOKEN": "x"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_issue_per_alert_even_when_rerun(self):
        gh, cwd = FakeGitHub(), os.getcwd()
        os.chdir(self.repo)
        try:
            with self.env, mock.patch.object(notify, "api", gh):
                notify.main([self.before, self.after])
                notify.main([self.before, self.after])       # workflow re-run
                notify.main(["--all"])                       # cloud step over everything
        finally:
            os.chdir(cwd)
        self.assertEqual(len(gh.issues), 1)
        body = gh.issues[0]["body"]
        self.assertTrue(body.startswith("@me "))             # the mention is what makes GitHub email (Phase 0)
        self.assertIn("20 new matching jobs", body)
        self.assertIn("| Strong fit | [Product Designer 0](https://x/0) | Acme | Austin, TX, US | Not shown | 30 Nov | Matches payments |", body)
        self.assertIn("score and how it was worked out are in its details", body)
        self.assertIn("2 more scored low", body)
        self.assertIn("Beta", body)
        self.assertEqual(gh.issues[0]["labels"], ["job-alert"])


class GitHubHiccupTest(NotifyTest):
    """GitHub fails on its side (Dec 10: a 500 creating the issue): retry, then end with a warning
    (no "run failed" email); the next run sends the alert, saying it's late."""

    def call(self, args, gh, now):
        cwd = os.getcwd()
        os.chdir(self.repo)
        try:
            with self.env, mock.patch.object(notify, "api", gh):
                return notify.main(args, now=now)
        finally:
            os.chdir(cwd)

    def responses(self, *outcomes):
        """urlopen that fails or answers in turn; records the waits between tries."""
        outcomes, waits = list(outcomes), []

        def urlopen(req, timeout):
            o = outcomes.pop(0)
            if isinstance(o, Exception):
                raise o
            r = mock.MagicMock()
            r.__enter__.return_value.read.return_value = json.dumps(o).encode()
            return r
        return urlopen, waits

    def error(self, code):
        import urllib.error
        return urllib.error.HTTPError("u", code, "x", {}, None)

    def test_retries_github_errors_then_succeeds(self):
        urlopen, waits = self.responses(self.error(500), self.error(502), {"ok": 1})
        with self.env, mock.patch.object(notify.urllib.request, "urlopen", urlopen), \
                mock.patch.object(notify, "_sleep", waits.append):
            self.assertEqual(notify.api("POST", "/x", {}), {"ok": 1})
        self.assertEqual(waits, [10, 30])

    def test_gives_up_as_github_down_but_our_bugs_still_fail(self):
        import urllib.error
        urlopen, waits = self.responses(*[self.error(500)] * 4)
        with self.env, mock.patch.object(notify.urllib.request, "urlopen", urlopen), \
                mock.patch.object(notify, "_sleep", waits.append):
            self.assertRaises(notify.GitHubDown, notify.api, "POST", "/x", {})
        urlopen, waits = self.responses(self.error(422))
        with self.env, mock.patch.object(notify.urllib.request, "urlopen", urlopen):
            self.assertRaises(urllib.error.HTTPError, notify.api, "POST", "/x", {})

    def test_github_down_is_a_warning_and_the_next_run_sends_it_late(self):
        from datetime import datetime, timedelta, timezone
        found = datetime(2026, 11, 30, 10, tzinfo=timezone.utc)

        def down(method, path, body=None):
            raise notify.GitHubDown("POST /issues: HTTP Error 500")
        self.assertEqual(self.call([self.before, self.after], down, found + timedelta(minutes=2)), 0)
        gh = FakeGitHub()
        self.call([self.after, self.after], gh, found + timedelta(hours=2))   # next push, no new alert
        self.assertEqual(len(gh.issues), 1)
        self.assertTrue(gh.issues[0]["body"].startswith("This email is late: these jobs were found at 2026-11-30 10:00 UTC"))
        self.assertIn("@me Job Alert found", gh.issues[0]["body"])
        self.call(["--all"], gh, found + timedelta(hours=3))
        self.assertEqual(len(gh.issues), 1)                                  # still once

    def test_own_alert_is_never_called_late_and_old_ones_are_left(self):
        from datetime import datetime, timedelta, timezone
        found = datetime(2026, 11, 30, 10, tzinfo=timezone.utc)
        gh = FakeGitHub()
        self.call([self.before, self.after], gh, found + timedelta(hours=8))   # pushed late (computer was offline)
        self.assertNotIn("late", gh.issues[0]["body"])
        gh = FakeGitHub()
        self.call(["--all"], gh, found + timedelta(days=4))                    # too old to catch up
        self.assertEqual(gh.issues, [])


class ScheduledRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.bare = root / "repo.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.bare)], check=True)
        self.folder = root / "data"

    def tearDown(self):
        self.tmp.cleanup()

    def services(self, folder, jobs):
        store = Store(folder)
        s = store.settings.get().changed("filters", titles=["product designer"]).changed("app", storage="github")
        store.settings.save(s)
        return Services(store, FakeSource(jobs), FakeCatalog("acme"), FakeConnectivity(), finder=None)

    def test_github_run_claims_checks_alerts_and_pushes(self):
        remote = GitRemote(self.folder, url=self.bare.as_uri())
        remote.init()
        svc = self.services(self.folder, {"acme": [job("acme", 1)]})
        result = scheduled_run(svc, remote=remote)
        self.assertTrue(result.ran)
        self.assertEqual(result.sync_status, "ok")
        files = subprocess.run(["git", "ls-tree", "-r", "--name-only", "main"], cwd=self.bare, capture_output=True,
                               text=True).stdout.split()
        self.assertIn(f"alerts/{result.alert['id']}.json", files)
        self.assertIn("run_claim.json", files)
        again = scheduled_run(svc, remote=remote)               # within the interval: someone (we) just ran
        self.assertFalse(again.ran)

    def test_local_storage_runs_without_a_repo(self):
        svc = self.services(self.folder, {"acme": [job("acme", 1)]})
        result = scheduled_run(svc, remote=None)
        self.assertTrue(result.ran)
        self.assertEqual(len(svc.store.alerts.all()), 1)


class CloudOnceADayTest(unittest.TestCase):
    def due(self, last, now):
        from jobalert.app.scheduled import cloud_due
        from jobalert.settings import Settings
        return cloud_due(Settings().changed("app", timezone="America/New_York"), last, now)[0]

    def test_first_chance_from_4am_local_then_not_again_that_day(self):
        self.assertFalse(self.due("2026-12-03T10:00:00Z", "2026-12-04T08:59:00Z"))   # 3:59 am
        self.assertTrue(self.due("2026-12-03T10:00:00Z", "2026-12-04T09:00:00Z"))    # 4:00 am
        self.assertFalse(self.due("2026-12-04T09:00:00Z", "2026-12-04T13:17:00Z"))   # already today
        self.assertTrue(self.due("2026-12-03T20:00:00Z", "2026-12-04T11:00:00Z"))    # late yesterday still runs today
        self.assertFalse(self.due("2026-12-04T22:00:00Z", "2026-12-05T01:00:00Z"))   # 8 pm the same local day


if __name__ == "__main__":
    unittest.main()
