"""Tests for jobalert/adapters/storage/.  Run:  python3 -m unittest discover -s tests -v"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.storage.jobs_repo import THIS
from jobalert.adapters.storage import (FORMAT, FormatTooNew, Store, data_format, files, job_key,  # noqa: E402
                                       merge_statuses_and_notes, prune_descriptions)
from jobalert.domain import Job  # noqa: E402
from jobalert.settings import Settings  # noqa: E402

T1, T2, T3 = "2026-11-01T10:00:00Z", "2026-11-02T10:00:00Z", "2026-11-03T10:00:00Z"
ACME = "Acme, Inc."


def job(i, title="Product Designer", desc="Design things."):
    return Job(ACME, str(i), title, f"https://acme.example/jobs/{i}", ["New York, NY"], "2026-11-01", desc, f"R{i}")


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = Store(self.root)

    def tearDown(self):
        self.tmp.cleanup()


class FormatTest(StoreTestCase):
    def test_new_folder_gets_format_and_folders(self):
        self.assertEqual(json.loads((self.root / "format.json").read_text()), {"format": FORMAT})
        self.assertTrue((self.root / "jobs").is_dir() and (self.root / "descriptions").is_dir())

    def test_newer_format_opens_read_only(self):
        """A newer version changed the data format: readable, never written (tests/test_versions.py)."""
        (self.root / "format.json").write_text('{"format": 99}')
        store = Store(self.root)
        self.assertIn("newer", store.too_new)
        self.assertEqual(store.statuses.all(), {})
        with self.assertRaises(FormatTooNew):
            store.statuses.set("x", "Saved")
        self.assertEqual(json.loads((self.root / "format.json").read_text()), {"format": 99})

    def test_migration_runs_once_per_step(self):
        calls = []
        (self.root / "format.json").write_text('{"format": 0}')
        with mock.patch.dict(data_format.MIGRATIONS, {0: lambda s: calls.append("0->1")}):
            Store(self.root)
            Store(self.root)
        self.assertEqual(calls, ["0->1"])


class FilesTest(StoreTestCase):
    def test_failed_write_keeps_old_file_and_leaves_no_temp(self):
        p = self.root / "x.json"
        files.write_atomic(p, "old")
        with mock.patch("os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                files.write_atomic(p, "new")
        self.assertEqual(p.read_text(), "old")
        self.assertEqual([f for f in os.listdir(self.root) if f.endswith(".tmp")], [])

    def test_files_are_readable_json(self):
        self.store.settings.save(Settings().changed("filters", titles=["b", "a"]))
        text = (self.root / "settings.json").read_text()
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(json.loads(text)["filters"]["titles"], ["b", "a"])


class SettingsTest(StoreTestCase):
    def test_defaults_and_save(self):
        self.assertEqual(self.store.settings.get().app.fetch_every_hours, 2)
        s = self.store.settings.get().changed("filters", titles=["product designer"]).changed("app", paused=True)
        self.store.settings.save(s)
        loaded = Store(self.root).settings.get()
        self.assertEqual(loaded.filters.titles, ("product designer",))
        self.assertTrue(loaded.app.paused)
        self.assertEqual(loaded.app.window_days, 7)
        self.assertEqual(loaded, s)

    def test_unknown_setting_refused_when_changing(self):
        with self.assertRaises(KeyError):
            Settings().changed("filters", titel=["x"])

    def test_newer_versions_settings_are_skipped_and_kept(self):
        """Another computer on a newer version saved settings this one doesn't know."""
        (self.root / "settings.json").write_text(json.dumps(
            {"app": {"email_posted_days": 3, "future_option": 5}, "filters": {"titles": ["ux"], "future": {"x": 1}},
             "future_section": {"a": 1}, "saved_at": "2026-12-01T00:00:00Z"}))
        s = self.store.settings.get()
        self.assertEqual((s.app.email_posted_days, s.filters.titles), (3, ("ux",)))
        self.store.settings.save(s.changed("app", paused=True))
        saved = json.loads((self.root / "settings.json").read_text())
        self.assertEqual(saved["app"]["future_option"], 5)
        self.assertEqual(saved["filters"]["future"], {"x": 1})
        self.assertEqual(saved["future_section"], {"a": 1})
        self.assertTrue(saved["app"]["paused"])

    def test_values_of_the_wrong_kind_take_the_default(self):
        (self.root / "settings.json").write_text(json.dumps(
            {"app": {"fetch_every_hours": "often", "paused": 1, "window_days": 3},
             "filters": {"titles": "ux", "location": 5}}))
        s = self.store.settings.get()
        self.assertEqual((s.app.fetch_every_hours, s.app.paused, s.app.window_days), (2, False, 3))
        self.assertEqual((s.filters.titles, s.filters.location.countries), ((), ("US",)))
        self.assertEqual(len(self.store.settings.problems), 4)

    def test_no_secret_settings(self):
        flat = json.dumps(Settings().to_dict())
        self.assertNotIn("token", flat)
        self.assertNotIn("secret", flat)


class JobsTest(StoreTestCase):
    """The jobs store only persists; what's new or closed is tested in test_lifecycle.py."""

    def test_save_and_load(self):
        self.store.jobs.save(ACME, {"1": {"first_seen": T1, "title": "Product Designer"}})
        self.assertEqual(Store(self.root).jobs.of_company(ACME),
                         {"1": {"first_seen": T1, "title": "Product Designer", "by": THIS}})
        self.assertEqual(self.store.jobs.of_company("Nobody"), {})

    def test_all_and_companies(self):
        self.store.jobs.save(ACME, {"1": {"first_seen": T1}})
        self.store.jobs.save("Beta LLC", {"9": {"first_seen": T1}})
        self.assertEqual(sorted(self.store.jobs.companies()), [ACME, "Beta LLC"])
        self.assertEqual(sorted((c, j) for c, j, _ in self.store.jobs.all()), [(ACME, "1"), ("Beta LLC", "9")])

    def test_update_adds_fields(self):
        self.store.jobs.save(ACME, {"1": {"first_seen": T1}})
        self.store.jobs.update(ACME, {"1": {"score": 7}, "missing": {"score": 1}})
        self.assertEqual(self.store.jobs.of_company(ACME), {"1": {"first_seen": T1, "score": 7, "by": THIS}})

    def test_odd_job_ids_are_file_safe(self):
        self.store.descriptions.save(ACME, "a/b?c", "Design things.")
        self.assertEqual(self.store.descriptions.get(ACME, "a/b?c"), "Design things.")


class PruningTest(StoreTestCase):
    def test_prune_keeps_recent_and_applied(self):
        self.store.jobs.save(ACME, {i: {"first_seen": T1} for i in ("1", "2", "3")})
        for i in ("1", "2", "3"):
            self.store.descriptions.save(ACME, i, "Design things.")
        self.store.statuses.set(job_key(ACME, "2"), "Applied", at=T1)
        self.store.statuses.set(job_key(ACME, "3"), "Dismissed", at=T1)
        self.assertEqual(prune_descriptions(self.store, now="2027-03-01T00:00:00Z"), 2)
        self.assertEqual(self.store.descriptions.get(ACME, "1"), "")
        self.assertEqual(self.store.descriptions.get(ACME, "2"), "Design things.")
        self.assertEqual(prune_descriptions(self.store, now="2026-11-05T00:00:00Z"), 0)


class StatusesAndNotesTest(StoreTestCase):
    def test_status_history_and_default(self):
        k = job_key(ACME, "1")
        self.assertEqual(self.store.statuses.get(k), "New")
        for at, status in ((T1, "Saved"), (T2, "Applied"), (T3, "Saved")):
            self.store.statuses.set(k, status, at=at)
        rec = self.store.statuses.all()[k]
        self.assertEqual(rec["status"], "Saved")
        self.assertEqual([h["status"] for h in rec["history"]], ["Saved", "Applied", "Saved"])

    def test_bad_status_refused(self):
        with self.assertRaises(ValueError):
            self.store.statuses.set("acme-inc:1", "Maybe")

    def test_merge_later_change_wins(self):
        with tempfile.TemporaryDirectory() as d:
            other = Store(d)
            a, b = job_key(ACME, "1"), job_key(ACME, "2")
            self.store.statuses.set(a, "Applied", at=T2)
            other.statuses.set(a, "Dismissed", at=T1)          # older: loses
            other.statuses.set(b, "Saved", at=T1)              # only there: kept
            self.store.notes.set(a, "old", at=T1)
            other.notes.set(a, "recruiter: Sam", at=T3)        # newer: wins
            merge_statuses_and_notes(self.store, other)
        self.assertEqual(self.store.statuses.get(a), "Applied")
        self.assertEqual(self.store.statuses.get(b), "Saved")
        self.assertEqual(self.store.notes.get(a), "recruiter: Sam")


class CompaniesAndRunsTest(StoreTestCase):
    def test_company_changes_and_state(self):
        self.store.companies.change(lambda c: c["excluded"].append("Beta LLC"))
        self.store.companies.save_states({ACME: {"failed_days": ["2026-11-01"]}})
        self.store.companies.save_states({ACME: {"failed_days": ["2026-11-01"], "defunct": True}})
        st = Store(self.root).companies.states()[ACME]
        self.assertEqual(st["failed_days"], ["2026-11-01"])
        self.assertTrue(st["defunct"])
        self.assertEqual(self.store.companies.get()["excluded"], ["Beta LLC"])

    def test_runs_keep_last_n(self):
        for i in range(5):
            self.store.runs.record("laptop", {"new": i}, at=f"2026-11-0{i + 1}T00:00:00Z", keep=3)
        self.store.runs.record("cloud", {"new": 0, "skipped": 4}, at=T3, keep=3)
        r = self.store.runs.get()
        self.assertEqual(r["last_laptop"], "2026-11-05T00:00:00Z")
        self.assertEqual(r["last_cloud"], T3)
        self.assertEqual(len(r["history"]), 3)


if __name__ == "__main__":
    unittest.main()
