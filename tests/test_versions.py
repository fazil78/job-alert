"""Computers on different app versions sharing one data folder never crash or undo each other.

Two kinds of drift (domain/versions.py):
  - one computer, older then newer version: data saved by every released version stays readable
    (tests/compat/<version>, made by maintainer/make_compat_sample.py with that version);
  - two computers (or the cloud) on different versions at the same time: an older version skips
    and keeps what it doesn't know, and never overwrites what a newer version worked out."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.git_remote import GitRemote  # noqa: E402
from jobalert.adapters.storage import Store, job_key  # noqa: E402
from jobalert.adapters.storage import jobs_repo  # noqa: E402
from jobalert.app import run_check  # noqa: E402
from jobalert.app.alerts import record_alert  # noqa: E402
rescore_module = sys.modules["jobalert.app.rescore"]
from jobalert.app.refilter import refilter, tidy  # noqa: E402
from jobalert.app.sync import sync  # noqa: E402
from jobalert.core import sync as rules  # noqa: E402
from jobalert.domain import versions  # noqa: E402
from test_check_run import FakeCatalog, FakeConnectivity, FakeSource, job  # noqa: E402
from jobalert.app import check_run as _check_run  # noqa: E402

_check_run.RETRY_PAUSE = 0      # no waiting before the second try

COMPAT = Path(__file__).resolve().parent / "compat"
T1, T2, T3, T4 = (f"2026-11-0{d}T10:00:00Z" for d in (1, 2, 3, 4))
THIS = jobs_repo.THIS


def as_version(version):
    """Act as another app version (the version stamp is read from these two places)."""
    return mock.patch.multiple(jobs_repo, THIS=version), mock.patch.object(rescore_module, "THIS", version)


class OldVersion:
    def __init__(self, version="0.0.1"):
        self.patches = as_version(version)

    def __enter__(self):
        for p in self.patches:
            p.start()

    def __exit__(self, *exc):
        for p in self.patches:
            p.stop()


class NewVersion(OldVersion):
    def __init__(self):
        super().__init__("99.0.0")


def matched(score, **more):
    return {"first_seen": T1, "last_seen": T1, "matched": True, "score": score, "fit_label": "Good fit", **more}


class VersionOrderTest(unittest.TestCase):
    def test_newer(self):
        self.assertTrue(versions.newer("0.2.10", "0.2.9"))
        self.assertTrue(versions.newer("0.2.7", None))          # saved before versions were noted
        self.assertFalse(versions.newer("0.2.7", "0.2.7"))
        self.assertFalse(versions.newer("odd", "0.0.1"))


class JobRecordMergeTest(unittest.TestCase):
    def test_details_only_one_copy_has_are_kept(self):
        a = {"first_seen": T1, "last_seen": T2, "future_detail": "x"}
        b = {"first_seen": T1, "last_seen": T3, "other_detail": 1}
        out = rules.merge_job_record(a, b)
        self.assertEqual((out["future_detail"], out["other_detail"], out["last_seen"]), ("x", 1, T3))

    def test_newer_versions_judgement_wins_over_a_later_older_copy(self):
        new = matched(10, by="0.3.0", last_seen=T2, fit_label="Strong fit")
        old = matched(4, by="0.2.7", last_seen=T3, fit_label="Fair fit")
        out = rules.merge_job_record(old, new)
        self.assertEqual((out["score"], out["fit_label"], out["by"], out["last_seen"]), (10, "Strong fit", "0.3.0", T3))

    def test_a_blank_never_replaces_a_known_detail(self):
        a = matched(5, by=THIS, last_seen=T3, posted="", locations=[])
        b = matched(5, by=THIS, last_seen=T2, posted="2026-10-30", locations=["Austin, TX"])
        out = rules.merge_job_record(a, b)
        self.assertEqual((out["posted"], out["locations"]), ("2026-10-30", ["Austin, TX"]))

    def test_reopening_is_not_undone_by_an_older_closed_copy(self):
        closed = {"first_seen": T1, "last_seen": T1, "closed": T2}
        reopened = {"first_seen": T1, "last_seen": T3, "reopened": T3}
        for out in (rules.merge_job_record(closed, reopened), rules.merge_job_record(reopened, closed)):
            self.assertNotIn("closed", out)
            self.assertEqual(out["reopened"], T3)

    def test_earliest_first_seen(self):
        out = rules.merge_job_record({"first_seen": T2, "last_seen": T3}, {"first_seen": T1, "last_seen": T2})
        self.assertEqual(out["first_seen"], T1)

    def test_company_health_keeps_details_only_one_copy_has(self):
        mine = {"state": {"X": {"last_ok": T3, "failed_days": []}}}
        theirs = {"state": {"X": {"last_ok": T1, "failed_days": [], "future": 1}}}
        self.assertEqual(rules.merge_companies(mine, theirs)["state"]["X"], {"last_ok": T3, "failed_days": [], "future": 1})


class StampTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_an_older_version_cannot_overwrite_what_a_newer_one_worked_out(self):
        with NewVersion():
            self.store.jobs.save("Acme", {"1": matched(10, posted="2026-10-30", future_detail="x")})
        with OldVersion():
            rec = self.store.jobs.of_company("Acme")["1"]
            self.store.jobs.save("Acme", {"1": {**rec, "score": 2, "matched": False, "hidden_reason": "old rule",
                                                "posted": "", "last_seen": T3}})
        saved = self.store.jobs.of_company("Acme")["1"]
        self.assertEqual((saved["score"], saved["matched"], saved["posted"]), (10, True, "2026-10-30"))
        self.assertNotIn("hidden_reason", saved)
        self.assertEqual((saved["last_seen"], saved["future_detail"], saved["by"]), (T3, "x", "99.0.0"))

    def test_older_versions_refilter_and_rescore_leave_newer_jobs_alone(self):
        self.store.settings.save(self.store.settings.get().changed("filters", titles=["nothing like it"]))
        with NewVersion():
            self.store.jobs.save("Acme", {"1": matched(10, title="Product Designer")})
        with OldVersion():
            self.assertEqual(refilter(self.store), (0, 0))
            self.assertEqual(tidy(self.store)[1], 0)
        self.assertEqual(self.store.jobs.of_company("Acme")["1"]["score"], 10)

    def test_a_newer_version_works_out_older_jobs_again_once(self):
        self.store.settings.save(self.store.settings.get().changed("scoring", fit_words=["B2B"]))
        self.store.descriptions.save("Acme", "1", "B2B design.")
        with OldVersion():
            self.store.jobs.save("Acme", {"1": matched(0, title="Product Designer")})
        self.assertEqual(tidy(self.store)[1], 1)
        rec = self.store.jobs.of_company("Acme")["1"]
        self.assertEqual(rec["by"], THIS)
        self.assertGreater(rec["score"], 0)
        self.assertEqual(tidy(self.store)[1], 0)


class OldDataTest(unittest.TestCase):
    """Data saved by each released version: this version reads it and checks on top of it."""

    def test_every_released_versions_data(self):
        folders = sorted(p for p in COMPAT.iterdir() if p.is_dir())
        self.assertTrue(folders)
        for folder in folders:
            with self.subTest(version=folder.name), tempfile.TemporaryDirectory() as tmp:
                shutil.copytree(folder, tmp, dirs_exist_ok=True)
                store = Store(tmp)
                before = store.jobs.of_company("Acme")
                self.assertEqual(store.statuses.get(job_key("Acme", "1")), "Applied")
                source = FakeSource({"Acme": [job("Acme", 1), job("Acme", 3)], "Beta": [job("Beta", 7)]})
                report = run_check(store, source, FakeCatalog("Acme", "Beta"), FakeConnectivity(), now=T4)
                record_alert(store, report)
                self.assertEqual(report.status, "ok")
                self.assertEqual([s.job.job_id for s in report.new_matches], ["3"])   # nothing old is new again
                after = store.jobs.of_company("Acme")
                self.assertEqual(after["1"]["first_seen"], before["1"]["first_seen"])
                self.assertEqual(after["1"]["posted"], before["1"]["posted"])
                self.assertEqual(after["1"]["by"], THIS)


class NewerDataTest(unittest.TestCase):
    """Data saved by a newer version, with details this version has never heard of."""

    def test_runs_and_keeps_what_it_does_not_know(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(COMPAT / "0.2.6", tmp, dirs_exist_ok=True)
            root = Path(tmp)

            def add(rel, fn):
                d = json.loads((root / rel).read_text())
                fn(d)
                (root / rel).write_text(json.dumps(d))

            add("settings.json", lambda d: (d["app"].update(future_option=5), d.update(future_section={"a": 1})))
            add("jobs/acme.json", lambda d: d["jobs"]["1"].update(future_detail="x", by="99.0.0"))
            add("companies.json", lambda d: d["state"]["Acme"].update(future=1))
            add("runs.json", lambda d: (d.update(future=1), d["history"][-1].update(future=1)))
            add("statuses.json", lambda d: d[job_key("Acme", "1")].update(future=1))
            store = Store(tmp)
            source = FakeSource({"Acme": [job("Acme", 1)], "Beta": [job("Beta", 7)]})
            report = run_check(store, source, FakeCatalog("Acme", "Beta"), FakeConnectivity(), now=T4)
            record_alert(store, report)
            store.settings.save(store.settings.get().changed("app", paused=False))
            self.assertEqual(report.status, "ok")
            rec = store.jobs.of_company("Acme")["1"]
            self.assertEqual((rec["future_detail"], rec["by"], rec["last_seen"]), ("x", "99.0.0", T4))
            self.assertEqual(json.loads((root / "settings.json").read_text())["future_section"], {"a": 1})
            self.assertEqual(store.companies.states()["Acme"].get("future"), 1)


class NewerFormatTest(unittest.TestCase):
    """A newer version changed how data is saved, which this version can't read safely."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        Store(self.root)
        (self.root / "format.json").write_text('{"format": 99}')

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_check_waits_for_the_update_and_writes_nothing(self):
        from jobalert.app.scheduled import scheduled_run
        services = mock.Mock(store=Store(self.root))
        before = sorted((p.name, p.stat().st_mtime_ns) for p in self.root.rglob("*") if p.is_file())
        result = scheduled_run(services, remote=mock.Mock())
        self.assertFalse(result.ran)
        self.assertIn("update needed", result.reason)
        self.assertEqual(sorted((p.name, p.stat().st_mtime_ns) for p in self.root.rglob("*") if p.is_file()), before)

    def test_the_computer_updates_itself(self):
        from jobalert.app import local
        checks, starts = [], []
        out = local._update_needed(mock.Mock(), "data format 99", lambda install, every_hours: checks.append(every_hours),
                                   start=lambda install: starts.append(1) or True)
        self.assertEqual((checks, starts), ([1], [1]))
        self.assertIn("updating", out)


class DriftTest(unittest.TestCase):
    def test_behind_only_after_a_few_days(self):
        history = [{"at": "2026-12-01T10:00:00Z", "version": "0.2.6"},
                   {"at": "2026-12-02T10:00:00Z", "version": "0.2.8"},
                   {"at": "2026-12-03T10:00:00Z", "version": "0.2.9"}, {"at": "2026-12-03T11:00:00Z"}]
        self.assertEqual(versions.behind(history, "0.2.7", "2026-12-04"), "")
        self.assertEqual(versions.behind(history, "0.2.7", "2026-12-06"), "0.2.9")
        self.assertEqual(versions.behind(history, "0.2.9", "2026-12-30"), "")

    def test_runs_note_the_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(tmp)
            run_check(store, FakeSource(), FakeCatalog("Acme"), FakeConnectivity(), now=T1)
            self.assertEqual(store.runs.get()["history"][-1]["version"], THIS)


class MixedVersionsSyncTest(unittest.TestCase):
    """Two computers on different versions through one repo (a bare repo stands in for GitHub)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo = root / "repo.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.repo)], check=True)
        self.a, self.b = self.computer(root / "a"), self.computer(root / "b")

    def tearDown(self):
        self.tmp.cleanup()

    def computer(self, folder):
        remote = GitRemote(folder, url=self.repo.as_uri())
        remote.init()
        return remote, Store(folder)

    def test_a_file_changed_on_one_side_is_not_undone(self):
        """What happened to the test repo's app copy: each computer put back its own old copy."""
        (ra, sa), (rb, sb) = self.a, self.b
        (ra.folder / "app").mkdir()
        (ra.folder / "app" / "code.py").write_text("old")
        ra.commit_all("app", paths=None)
        sync(ra)
        sync(rb)
        (ra.folder / "app" / "code.py").write_text("new")          # the maintainer updates it
        ra.commit_all("app", paths=None)
        sync(ra)
        for i in range(3):                  # both keep saving their own changes, as checks do
            sb.statuses.set(job_key("Acme", f"b{i}"), "Saved", at=T2)
            sync(rb)
            sa.statuses.set(job_key("Acme", f"a{i}"), "Saved", at=T3)
            sync(ra)
        for remote in (ra, rb):
            self.assertEqual(remote.read("HEAD", "app/code.py"), b"new")

    def test_old_and_new_versions_checking_the_same_jobs(self):
        (ra, sa), (rb, sb) = self.a, self.b
        for store in (sa, sb):
            s = store.settings.get().changed("filters", titles=["product designer"])
            store.settings.save(s.changed("scoring", fit_words=["B2B", "payments"]), at=T1)
        source = FakeSource({"Acme": [job("Acme", 1)]})
        source.posted = {"1": "2026-10-30"}
        with NewVersion():
            first = run_check(sa, source, FakeCatalog("Acme"), FakeConnectivity(), now=T1)
        self.assertEqual([s.job.job_id for s in first.new_matches], ["1"])
        sync(ra)
        sync(rb)
        new_score = sa.jobs.of_company("Acme")["1"]["score"]
        # The older computer scores differently (here: other fit words), and checks at the same
        # time as the newer one, which reads the posted date again.
        sb.settings.save(sb.settings.get().changed("scoring", fit_words=["nothing"]), at=T1)
        with OldVersion():
            old_run = run_check(sb, source, FakeCatalog("Acme"), FakeConnectivity(), now=T3)
            from jobalert.app.rescore import rescore
            rescore(sb, now=T3)
        with NewVersion():
            new_run = run_check(sa, source, FakeCatalog("Acme"), FakeConnectivity(), now=T2)
        self.assertEqual((old_run.new_matches, new_run.new_matches), ([], []))   # nothing emailed twice
        for _ in range(2):
            sync(ra)
            sync(rb)
        for store in (sa, sb):
            rec = store.jobs.of_company("Acme")["1"]
            self.assertEqual((rec["score"], rec["by"], rec["posted"]), (new_score, "99.0.0", "2026-10-30"))
            self.assertEqual((rec["last_seen"], rec["first_seen"]), (T3, T1))


if __name__ == "__main__":
    unittest.main()
