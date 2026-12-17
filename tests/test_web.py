"""Phase 4: what the screens ask for and can do (web/app.py), and the server's safety rules."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jobalert.adapters.storage import Store  # noqa: E402
from jobalert.adapters.system import Install  # noqa: E402
from jobalert.adapters.system.lock import single_run  # noqa: E402
from jobalert.app import background, local, setup_steps  # noqa: E402
from jobalert.domain.timeutil import now_iso  # noqa: E402
from jobalert.web import server as web_server  # noqa: E402
from jobalert.web.app import App, Problem  # noqa: E402


class FakeSecrets:
    token = None

    def get_token(self): return self.token                # noqa: E704
    def set_token(self, t): self.token = t                # noqa: E704
    def delete_token(self): self.token = None             # noqa: E704


class FakeAPI:
    repo = {"private": True, "can_write": True}

    def __init__(self, repo, token): pass                 # noqa: E704
    def repository(self): return FakeAPI.repo             # noqa: E704
    def token_expiry(self): return None                   # noqa: E704
    def actions_minutes_used(self, now): return 12.0      # noqa: E704


class Base(unittest.TestCase):
    titles = ["product designer"]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp")
        home = Path(self.tmp.name)
        self.install = Install(home / "base", home=home)
        self.install.make_folders()
        self.store = Store(self.install.data)
        if self.titles:
            self.store.settings.save(self.store.settings.get().changed("filters", titles=self.titles))
        self.manager = mock.Mock()
        self.app = App(self.install, FakeSecrets(), FakeAPI, self.manager)
        self.started = mock.patch.object(background, "start", return_value=True).start()
        self.addCleanup(mock.patch.stopall)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, company="Acme", jid="1", **more):
        recs = self.store.jobs.of_company(company)
        recs[jid] = {"matched": True, "title": "Product Designer", "first_seen": now_iso(), "fit_label": "Good fit",
                     "score": 7, "url": "https://x.example/1", "locations": ["Austin, TX"], **more}
        self.store.jobs.save(company, recs)
        return f"{company.lower()}:{jid}"


class JobsTest(Base):
    def test_closed_and_excluded_jobs_leave_new_but_stay_under_their_status(self):
        self.add(jid="1")
        self.add(jid="2", closed="2026-12-01")
        k3 = self.add(jid="3", closed="2026-12-01")
        self.add("Beta", "4")
        k5 = self.add("Beta", "5")
        for k in (k3, k5):
            self.app.set_status(k, "Applied")
        self.store.companies.change(lambda d: d["excluded"].append("Beta"))
        self.assertEqual(sorted((j["key"], j["status"]) for j in self.app.jobs()["jobs"]),
                         [("acme:1", "New"), (k3, "Applied"), (k5, "Applied")])

    def test_list_follows_changes_in_the_files(self):
        self.add(jid="1")
        self.assertEqual(len(self.app.jobs()["jobs"]), 1)
        self.add(jid="2")
        self.assertEqual(len(self.app.jobs()["jobs"]), 2)
        (self.install.data / "jobs" / "acme.json").unlink()
        self.assertEqual(self.app.jobs()["jobs"], [])

    def test_details_status_and_note(self):
        key = self.add()
        self.store.descriptions.save("Acme", "1", "Payments. 4+ years.")
        s = self.store.settings.get()
        self.store.settings.save(s.changed("scoring", fit_words=["payments", "B2B"]))
        before = self.install.pending.stat().st_mtime_ns
        self.app.set_status(key, "Saved")
        self.app.set_note(key, "call Ana")
        j = self.app.job(key)
        self.assertEqual((j["status"], j["note"], j["words"]), ("Saved", "call Ana", ["payments"]))
        self.assertGreater(self.install.pending.stat().st_mtime_ns, before)        # the schedule pushes it
        for bad in (("nope:1", "Saved"), (key, "Hired")):
            self.assertRaises(Problem, self.app.set_status, *bad)

    def test_wider_window_rescores(self):
        self.app.set_window(1)
        self.started.assert_not_called()
        self.app.set_window(30)
        self.started.assert_called_once()
        self.app.set_window(0)                                     # any time is the widest
        self.assertEqual(self.started.call_count, 2)
        self.assertRaises(Problem, self.app.set_window, 9999)

    def test_posted_and_found_dates(self):
        self.add(jid="1", first_seen="2026-12-04T20:21:50Z", posted="2026-11-03")           # Sony's case
        self.add(jid="2", first_seen="2026-12-04T20:21:50Z", posted="Posted 3 Days Ago")
        self.add(jid="3", first_seen="2026-12-04T20:21:50Z", posted="Posted 30+ Days Ago")
        self.add(jid="4", first_seen="2026-12-04T20:21:50Z", matched_at="2026-12-05T01:00:00Z")
        self.add("Beta", "5", first_seen="2026-12-01T10:00:00Z")
        self.add("Beta", "6", first_seen="2026-12-03T10:00:00Z")
        self.store.settings.save(self.store.settings.get().changed("app", timezone="America/New_York"))
        rows = {j["key"]: j for j in self.app.jobs()["jobs"]}
        one = rows["acme:1"]
        self.assertEqual((one["posted_day"], one["found"], one["age"]), ("2026-11-03", "2026-12-04T20:21:50Z", "2026-11-03"))
        self.assertEqual(rows["acme:2"]["posted_day"], "2026-12-01")
        self.assertEqual((rows["acme:3"]["posted_over_month"], rows["acme:4"]["posted_day"], rows["acme:4"]["age"]),
                         (True, "", "2026-12-04"))
        self.assertEqual([x["kind"] for x in one["found_why"]], ["new_company"])     # Acme's first jobs
        self.assertEqual([x["kind"] for x in rows["acme:4"]["found_why"]], ["new_company", "search"])
        self.assertEqual(rows["beta:6"]["found_why"], [])                              # Beta was read before

    def test_email_days_setting(self):
        self.app.save_settings("app", {"email_posted_days": 14})
        self.assertEqual(self.store.settings.get().app.email_posted_days, 14)
        self.app.save_settings("app", {"email_posted_days": 0})
        self.assertRaises(Problem, self.app.save_settings, "app", {"email_posted_days": 5})

    def test_csv_cant_run_formulas(self):
        self.add(title='=HYPERLINK("http://evil")')
        self.assertIn("\"'=HYPERLINK", self.app.export_csv())


class CheckNowTest(Base):
    def test_asks_the_schedule_and_refuses_when_it_shouldnt(self):
        self.app.check_now()
        self.assertTrue((self.install.base / "check-now").exists())
        self.manager.start_check.assert_called_once()
        self.assertRaises(Problem, self.app.check_now)                      # already starting
        background.report(self.install, "check", 0, 0, running=False)
        self.store.runs.record("laptop", {"status": "ok"})
        with self.assertRaises(Problem) as e:
            self.app.check_now()
        self.assertIn("in 5 minutes", str(e.exception))
        self.store.runs.record("laptop", {"status": "ok"}, at="2026-01-01T00:00:00Z")
        self.app.pause(True)
        self.assertRaises(Problem, self.app.check_now)

    def test_a_recheck_is_not_the_last_check(self):
        self.store.runs.record("laptop", {"status": "ok", "checked": 500}, at="2026-01-01T00:00:00Z")
        self.store.runs.record("laptop", {"status": "ok", "checked": 1, "only": ["Acme"]}, at="2026-01-01T01:00:00Z")
        st = self.app.state()
        self.assertEqual((st["last"]["at"], st["last_laptop"]), ("2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))
        self.assertEqual(self.app.activity()["runs"][0]["only"], ["Acme"])                 # still listed in Activity

    def test_a_check_that_never_starts_is_noticed(self):
        self.app.check_now()
        later = (datetime.now(timezone.utc) + timedelta(minutes=4)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertTrue(background.progress(self.install, "check", now=later)["stopped"])


class CompaniesTest(Base):
    def test_exclude_and_back_defunct_and_tags(self):
        name = self.app.companies()["lists"]["active"][0]["name"]
        self.app.company_action("exclude", name)
        self.assertEqual([c["name"] for c in self.app.companies()["lists"]["excluded"]], [name])
        self.app.company_action("include", name)
        self.app.company_action("defunct", name)
        self.assertEqual([c["name"] for c in self.app.companies()["lists"]["defunct"]], [name])
        self.app.company_action("include", name)
        self.app.company_action("tags", name, industries=["Telecom", "made up"])
        row = next(c for c in self.app.companies()["lists"]["active"] if c["name"] == name)
        self.assertEqual(row["industries"], ["Telecom"])
        self.assertRaises(Problem, self.app.company_action, "exclude", "Not a company")
        self.assertRaises(Problem, self.app.company_action, "fly", name)

    def test_activity_lists_app_updates(self):
        for at, version in (("2026-12-01T10:00:00Z", "0.2.1"), ("2026-12-02T10:00:00Z", "0.2.3"), ("2026-12-03T10:00:00Z", "0.2.3")):
            self.store.runs.record("laptop", {"status": "ok", "new": 0, "version": version}, at=at)
        self.store.runs.record("cloud", {"status": "ok", "new": 0, "version": "0.2.9"}, at="2026-12-04T10:00:00Z")
        self.assertEqual(self.app.activity()["updates"],
                         [{"at": "2026-12-02T10:00:00Z", "from": "0.2.1", "to": "0.2.3", "by": True}])
        self.install.save(version="0.2.3")
        local.note_update(self.install, "0.2.3")                # installed again: not an update
        local.note_update(self.install, "0.2.22")
        new = self.app.activity()["updates"][-1]
        self.assertEqual((new["from"], new["to"], new.get("by")), ("0.2.3", "0.2.22", None))

    def test_a_refused_recheck_is_reported(self):
        from jobalert.domain.errors import RateLimited
        name = next(c.name for c in self.app.services.catalog.companies() if c.source == "workday" and not c.careers_url)
        self.store.companies.save_states({name: {"failed_days": ["2026-12-01", "2026-12-02", "2026-12-03"]}})
        with mock.patch("jobalert.adapters.readers.ReaderJobSource.fetch", side_effect=RateLimited("429")), \
                mock.patch("jobalert.app.check_run.RETRY_PAUSE", 0), \
                mock.patch("jobalert.adapters.network.InternetCheck.online", return_value=True):
            r = background.run(self.install, "quiet", [name], wait=0)
        self.assertEqual((r["refused"], r["board"], r["needs_reader"]), ([name], "workday", []))
        self.assertTrue(self.store.companies.states()[name]["failed_days"])

    def test_work_whose_process_ended_isnt_running(self):
        done = subprocess.Popen([sys.executable, "-c", "pass"])
        done.wait()
        background.report(self.install, "quiet", 0, 1, pid=done.pid)
        self.assertTrue(background.progress(self.install, "quiet")["stopped"])      # it blocked Re-check for 20 minutes
        background.report(self.install, "quiet", 0, 1)
        self.assertTrue(background.progress(self.install, "quiet")["running"])

    def test_the_page_can_sync_while_a_check_runs(self):
        from jobalert.adapters.system.lock import single_run
        from jobalert.app.sync import SyncResult
        self.store.settings.save(self.store.settings.get().changed("app", storage="github", github_repo="me/data"))
        with mock.patch("jobalert.web.app.sync", return_value=SyncResult("ok")) as synced, mock.patch.object(App, "_remote"), \
                single_run(self.install.base / "check.lock"):
            self.assertRaises(Problem, self.app.sync)                  # something else holds it (a restore, a switch)
            background.report(self.install, "check", 10, 515)
            self.assertEqual(self.app.sync(), {"ok": True})
            self.assertEqual(synced.call_count, 1)

    def test_new_means_posted_or_found(self):
        old, day = "2026-12-01T10:00:00Z", "2026-12-16T19:31:32Z"
        self.add(jid="0", first_seen=old)                                                # Acme was read before
        self.add(jid="1", first_seen=day, posted="2026-12-09")                           # Robinhood's case: shown to everyone late
        self.add(jid="2", first_seen=old, posted="Posted Today", matched_at=day, matched_why="title")      # Visa's: renamed
        self.add(jid="3", first_seen=old, posted="2026-11-20", matched_at=day, matched_why="search")       # a new search: by posted date
        self.add(jid="4", first_seen=day, posted="2026-12-15")
        self.add("Beta", "5", first_seen=day, posted="2026-10-01")                       # Beta was just added: by posted date
        r = {j["key"]: j for j in self.app.jobs()["jobs"]}
        self.assertEqual([r[k]["age"] for k in ("acme:1", "acme:2", "acme:3", "acme:4", "beta:5")],
                         ["2026-12-16", "2026-12-16", "2026-11-20", "2026-12-16", "2026-10-01"])
        self.assertEqual([r[k]["found_late"] for k in ("acme:1", "acme:2", "acme:3", "acme:4", "beta:5")],
                         [True, False, False, False, False])
        self.assertEqual((r["acme:2"]["posted_day"], r["acme:2"]["found"], r["acme:2"]["first_seen"]), ("2026-12-16", day, old))

    def test_possibly_the_same_lists_every_pair_and_counts_down(self):
        pairs = self.app.companies()["suggestions"]
        self.assertGreater(len(pairs), 20)           # it used to stop at 20, so the count never moved
        a, b = pairs[0], pairs[1]
        self.app.company_action("merge", a["keep"], other=a["other"])
        self.assertEqual(len(self.app.companies()["suggestions"]), len(pairs) - 1)
        self.app.company_action("separate", b["keep"], other=b["other"])
        self.assertEqual(len(self.app.companies()["suggestions"]), len(pairs) - 2)
        self.app.company_action("unmerge", a["keep"], other=a["other"])
        self.assertEqual(len(self.app.companies()["suggestions"]), len(pairs) - 1)

    def test_check_yourself(self):
        rows = self.app.check_yourself()["companies"]
        self.assertTrue(rows and all(r["reason"] for r in rows))
        first = rows[0]["name"]
        due = self.app.state()["due"]
        self.app.company_action("checked", first)
        self.assertEqual(self.app.state()["due"], due - 1)
        self.app.company_action("unchecked", first)
        self.assertEqual(self.app.state()["due"], due)
        self.app.save_settings("scoring", {"industries": ["Telecom"]})
        self.assertLess(len(self.app.check_yourself()["companies"]), len(rows))

    def test_added_company_without_reader_is_listed_and_in_the_prompt(self):
        self.store.companies.change(lambda d: d["added"].append(
            {"name": "Portline", "careers_url": "https://portline.example/jobs", "source": "", "detail": ""}))
        self.assertEqual(self.app.companies()["need_reader"], ["Portline"])
        self.assertEqual(self.app.check_yourself()["companies"][0]["name"], "Portline")
        self.assertIn("portline.example", self.app.reader_prompt()["prompt"])


class SettingsTest(Base):
    def test_saves_and_rescores_only_after_setup(self):
        self.app.save_settings("filters", {"titles": ["UX Designer ", "ux designer"], "experience_years": [2, 6]})
        s = self.store.settings.get()
        self.assertEqual((s.filters.titles, s.filters.experience_years), (("ux designer",), (2, 6)))
        self.started.assert_called_with(self.install, "rescore")
        self.started.reset_mock()
        setup_steps.restart(self.install)
        self.app.save_settings("scoring", {"fit_words": ["B2B"]})
        self.started.assert_not_called()

    def test_refuses_bad_values(self):
        for section, change in (("filters", {"titles": []}), ("filters", {"experience_years": [7, 3]}),
                                ("filters", {"experience_years": [None, 3]}), ("app", {"fetch_every_hours": 0.01}),
                                ("app", {"github_repo": "evil/repo"}), ("filters", {"titles": "x"}),
                                ("filters", {"location": {"arrangements": []}}), ("scoring", {"low_score_threshold": None}),
                                ("nope", {}), ("scoring", {"points": {}})):
            with self.subTest(change=change):
                self.assertRaises(Problem, self.app.save_settings, section, change)

    def test_export_then_import_keeps_storage_and_secrets_out(self):
        s = self.store.settings.get().changed("app", storage="github", github_repo="me/data", email="a@b.c", paused=True)
        self.store.settings.save(s)
        d = self.app.export_settings()
        self.assertNotIn("me/data", json.dumps(d))
        self.assertNotIn("a@b.c", json.dumps(d))
        d["app"].update(github_repo="evil/x", storage="local", fetch_every_hours=4)
        d["scoring"]["fit_words"] = ["B2B"]
        self.app.import_settings(d)
        s = self.store.settings.get()
        self.assertEqual((s.app.github_repo, s.app.storage, s.app.paused), ("me/data", "github", True))
        self.assertEqual((s.app.fetch_every_hours, s.scoring.fit_words), (4, ("B2B",)))
        for bad in ({}, {"job_alert_settings": 1, "app": {"fetch_every_hours": 99}}, []):
            self.assertRaises(Problem, self.app.import_settings, bad)
        d["filters"]["from_a_newer_version"] = 1          # skipped, not refused
        self.app.import_settings(d)

    def test_github_actions_refused_on_local_storage(self):
        for f in (self.app.sync, self.app.send_test, self.app.minutes, self.app.switch_to_local):
            self.assertRaises(Problem, f)
        self.assertEqual(self.app.restore_points(), {"points": []})

    def test_busy_while_a_check_runs(self):
        with single_run(self.install.base / "check.lock") as mine:
            self.assertTrue(mine)
            self.assertRaises(Problem, self.app.start_over)
        self.assertEqual(self.app.start_over(), {"ok": True})
        self.assertEqual(self.store.__class__(self.install.data).settings.get().filters.titles, ())
        self.assertFalse(self.app.state()["setup"]["done"])


class SetupTest(Base):
    titles = []

    def test_local_path(self):
        self.assertEqual(self.app.state()["setup"]["saved"], 0)
        self.assertRaises(Problem, self.app.setup_save, 1)                  # no titles yet
        self.app.save_settings("filters", {"titles": ["ux designer"]})
        self.app.setup_save(1, timezone_name="America/New_York")
        self.app.setup_save(2, storage="local")
        self.assertFalse(setup_steps.ready_to_check(self.install, self.store.settings.get()))
        self.assertEqual(local.tick(self.install), "not set up yet")
        self.app.first_run()
        self.assertTrue(setup_steps.ready_to_check(self.install, self.store.settings.get()))
        self.assertFalse(self.app.state()["setup"]["done"])
        self.app.finish_setup()
        self.assertTrue(self.app.state()["setup"]["done"])
        self.assertEqual(self.store.settings.get().app.timezone, "America/New_York")

    def test_typing_titles_without_finishing_setup_doesnt_start_checks(self):
        self.app.setup_save(0, user="jane")
        self.app.save_settings("filters", {"titles": ["ux designer"]})
        self.assertEqual(local.tick(self.install), "not set up yet")

    def test_installs_from_before_setup_count_as_done(self):
        self.store.settings.save(self.store.settings.get().changed("filters", titles=["ux designer"]))
        self.assertTrue(self.app.state()["setup"]["done"])

    def test_token_check_messages(self):
        good = "github_pat_" + "a" * 30
        self.assertIn("username/job-alert-data", self.app.check_token("nope", good)["message"])
        self.assertFalse(self.app.check_token("me/data", "abc")["ok"])
        with mock.patch.object(FakeAPI, "repo", {"private": False, "can_write": True}):
            self.assertIn("public", self.app.check_token("me/data", good)["message"])
        with mock.patch.object(FakeAPI, "repo", {"private": True, "can_write": False}):
            self.assertIn("Contents", self.app.check_token("me/data", good)["message"])
        with mock.patch.object(FakeAPI, "repo", None):
            self.assertIn("can't open", self.app.check_token("me/data", good)["message"])
        self.assertTrue(self.app.check_token("me/data", good)["ok"])

    def test_connecting_fails_without_changing_anything(self):
        self.app.save_settings("filters", {"titles": ["ux designer"]})
        failed = {"ok": False, "message": "GitHub couldn't be reached."}
        with mock.patch("jobalert.web.app.github_setup.connect", return_value=failed):
            with self.assertRaises(Problem) as e:
                self.app.connect_github("me/data", "github_pat_" + "a" * 30)
        self.assertIn("Nothing changed", str(e.exception))
        self.assertIsNone(self.app.secrets.get_token())


class ConnectTest(Base):
    """Connecting GitHub, with a bare repository on this computer standing in for it."""
    TOKEN = "github_pat_" + "a" * 30

    def setUp(self):
        super().setUp()
        home = Path(self.tmp.name)
        bare = home / "hub" / "me" / "data.git"
        bare.parent.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
        config = home / "gitconfig"
        config.write_text(f'[url "file://{home}/hub/"]\n\tinsteadOf = https://github.com/\n')
        mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(config)}).start()
        shutil.copytree(ROOT / "template", self.install.base / "template")
        self.bare = bare

    def files(self):
        return subprocess.run(["git", "-C", str(self.bare), "ls-tree", "-r", "--name-only", "main"],
                              capture_output=True, text=True).stdout.split()

    def test_empty_repository_gets_the_data_and_the_workflows(self):
        self.app.set_status(self.add(), "Applied")
        r = self.app.connect_github("me/data", self.TOKEN)
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["message"], r["needs_search"]), ("", False))
        self.assertIn(".github/workflows/cloud-check.yml", self.files())
        self.assertIn("settings.json", self.files())
        self.assertEqual(self.app.secrets.get_token(), self.TOKEN)
        self.assertNotIn(self.TOKEN, "".join(p.read_text(errors="replace") for p in (self.install.data / ".git").glob("*") if p.is_file()))
        self.assertEqual(self.app.sync(), {"ok": True})
        self.assertEqual(len(self.app.send_test()["at"]), 20)
        self.assertTrue(any(f.startswith("alerts/") for f in self.files()))
        self.assertTrue(self.app.restore_points()["points"])
        # a second computer, new, loads everything
        home = Path(self.tmp.name) / "two"
        two = Install(home / "base", home=home)
        two.make_folders()
        shutil.copytree(ROOT / "template", two.base / "template")
        other = App(two, FakeSecrets(), FakeAPI, self.manager)
        self.assertFalse(other.state()["setup"]["done"])
        r = other.connect_github("me/data", self.TOKEN)
        self.assertTrue(r["loaded"])
        self.assertEqual([j["status"] for j in other.jobs()["jobs"]], ["Applied"])
        # and back to this computer only
        r = self.app.switch_to_local()
        self.assertEqual((r["ok"], r["jobs"]), (True, 1))
        self.assertEqual(self.app.state()["storage"], "local")
        self.assertEqual([j["status"] for j in self.app.jobs()["jobs"]], ["Applied"])

    def test_restore_brings_back_an_earlier_status(self):
        key = self.add()
        self.app.connect_github("me/data", self.TOKEN)
        point = self.app.restore_points()["points"][0]
        time.sleep(1.1)
        self.app.set_status(key, "Dismissed")
        self.app.sync()
        self.assertEqual(self.app.restore(point), {"ok": True})
        self.assertEqual(self.app.job(key)["status"], "New")
        self.assertRaises(Problem, self.app.restore, "2020-01-01T00:00:00Z")

    def test_start_over_in_github(self):
        self.add()
        r = self.app.connect_github("me/data", self.TOKEN, start_over=True)
        self.assertTrue(r["needs_search"])
        self.assertEqual(self.app.jobs()["jobs"], [])
        self.assertFalse(self.app.state()["setup"]["done"])
        self.assertTrue(list(self.install.base.glob("data.backup-*")))

    def test_unreachable_github_changes_nothing_then_start_over_works(self):
        self.add()
        self.app.connect_github("me/data", self.TOKEN)
        self.bare.rename(self.bare.with_name("gone"))
        self.assertEqual(self.app.switch_to_local(), {"ok": False, "unreachable": True})
        self.assertEqual(self.app.state()["storage"], "github")
        self.assertTrue(self.app.switch_to_local(start_over=True)["ok"])
        self.assertEqual(self.app.state()["storage"], "local")


class BackgroundTest(Base):
    def test_rescore_runs_again_if_settings_changed_meanwhile(self):
        mock.patch.stopall()
        background.report(self.install, "rescore", 0, 5)
        self.assertFalse(background.start(self.install, "rescore"))          # already running: remembered
        calls = []
        with mock.patch.dict(background.KINDS, rescore=lambda *a: calls.append(1) or {}):
            background.run(self.install, "rescore", wait=0)
        self.assertEqual(len(calls), 2)
        self.assertFalse(background.progress(self.install, "rescore")["running"])

    def test_failure_and_silence_are_shown(self):
        with mock.patch.dict(background.KINDS, rescore=mock.Mock(side_effect=ValueError("bad"))):
            self.assertRaises(ValueError, background.run, self.install, "rescore", wait=0)
        self.assertIn("bad", background.progress(self.install, "rescore")["error"])
        background.report(self.install, "quiet", 1, 9)
        self.assertTrue(background.progress(self.install, "quiet", now="2099-01-01T00:00:00Z")["stopped"])


class ServerTest(Base):
    def setUp(self):
        super().setUp()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), web_server.make_handler(self.app, "1", [0]))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.token = json.loads(self.ask("/session")[1])["token"]

    def ask(self, path, body=None, token=None, host=None):
        headers = {"X-Job-Alert-Token": token} if token else {}
        if host:
            headers["Host"] = host
        req = urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}{path}", body, headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read().decode(), r.headers
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode(), e.headers

    def test_token_and_host_rules(self):
        self.assertEqual(self.ask("/api/state")[0], 403)
        self.assertEqual(self.ask("/api/state", token=self.token)[0], 200)
        self.assertEqual(self.ask("/api/state", token=self.token, host="evil.example")[0], 403)
        self.assertEqual(self.ask("/session", host="evil.example")[0], 403)
        self.assertEqual(self.ask("/api/pause", b'{"paused": true}')[0], 403)
        self.assertFalse(self.store.settings.get().app.paused)
        self.assertEqual(self.ask("/api/pause", b'{"paused": true}', self.token)[0], 200)
        self.assertTrue(self.store.settings.get().app.paused)

    def test_only_listed_names_and_arguments(self):
        for path, body, code in (("/api/pause", None, 404), ("/api/jobs", b"{}", 404), ("/api/_remote", b"{}", 404),
                                 ("/api/jobs?x=1", None, 400), ("/api/pause", b'{"other": 1}', 400),
                                 ("/api/pause", b"[1]", 400), ("/api/pause", b"{", 400), ("/../server.py", None, 404),
                                 ("/api/set_status", b'{"key": "a:b", "status": "Saved"}', 422)):
            with self.subTest(path=path, body=body):
                self.assertEqual(self.ask(path, body, self.token)[0], code)
        for name in web_server.READS | web_server.ACTIONS:
            self.assertTrue(callable(getattr(App, name)), name)

    def test_an_unexpected_error_is_a_plain_message(self):
        with mock.patch.object(self.app, "jobs", side_effect=ZeroDivisionError("secret")), mock.patch("traceback.print_exc"):
            code, text, _ = self.ask("/api/jobs", token=self.token)
        self.assertEqual(code, 500)
        self.assertNotIn("secret", text)

    def test_page_files_and_what_they_load(self):
        for path in web_server.FILES:
            code, _, headers = self.ask(path)
            self.assertEqual(code, 200)
            self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        for f in web_server.STATIC.glob("*.js"):
            text = f.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"innerHTML|insertAdjacentHTML|document\.write|eval\(")    # job text is never markup
            for name in re.findall(r"from '\./(\w+\.js)'", text):
                self.assertIn(f"/{name}", web_server.FILES)
            for name in re.findall(r"\b(?:get|post)\('(\w+)'", text):
                self.assertIn(name, web_server.READS | web_server.ACTIONS)


if __name__ == "__main__":
    unittest.main()
