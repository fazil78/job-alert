"""Sync between two computers through one repo (FR9). Uses local git repos: no GitHub needed.

A bare repo stands in for the user's GitHub repo; two folders are two computers."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.git_remote import GitRemote  # noqa: E402
from jobalert.adapters.storage import Store, job_key  # noqa: E402
from jobalert.app.sync import sync  # noqa: E402
from jobalert.core import sync as rules  # noqa: E402

T1, T2, T3 = "2026-11-01T10:00:00Z", "2026-11-02T10:00:00Z", "2026-11-03T10:00:00Z"
K = job_key("Acme", "1")


class MergeRulesTest(unittest.TestCase):
    def test_job_records_newer_wins_keeps_first_seen(self):
        mine = {"1": {"first_seen": T1, "last_seen": T2, "score": 5}, "2": {"first_seen": T1}}
        theirs = {"1": {"first_seen": T2, "last_seen": T3, "score": 7}, "3": {"first_seen": T3}}
        out = rules.merge_job_records(mine, theirs)
        self.assertEqual(out["1"], {"first_seen": T1, "last_seen": T3, "score": 7})
        self.assertEqual(sorted(out), ["1", "2", "3"])

    def test_companies_prefs_later_and_state_by_news(self):
        mine = {"excluded": ["A"], "prefs_at": T2, "state": {"X": {"last_ok": T3}, "Y": {"last_ok": T1}}}
        theirs = {"excluded": [], "prefs_at": T1, "state": {"X": {"last_ok": T1}, "Y": {"last_ok": T2}}}
        out = rules.merge_companies(mine, theirs)
        self.assertEqual(out["excluded"], ["A"])
        self.assertEqual(out["state"], {"X": {"last_ok": T3}, "Y": {"last_ok": T2}})

    def test_runs_union(self):
        a = {"last_laptop": T2, "last_cloud": "", "history": [{"at": T1, "where": "laptop"}, {"at": T2, "where": "laptop"}]}
        b = {"last_laptop": T1, "last_cloud": T3, "history": [{"at": T1, "where": "laptop"}, {"at": T3, "where": "cloud"}]}
        out = rules.merge_runs(a, b)
        self.assertEqual([r["at"] for r in out["history"]], [T1, T2, T3])
        self.assertEqual((out["last_laptop"], out["last_cloud"]), (T2, T3))


class TwoComputers(unittest.TestCase):
    """A bare repo (the user's GitHub repo) and two computers' data folders."""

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

    def sync_both(self):
        for remote, _ in (self.a, self.b, self.a):
            self.assertEqual(sync(remote).status, "ok")


class TwoComputersTest(TwoComputers):
    def test_second_computer_gets_first_computers_data(self):
        (ra, sa), (rb, sb) = self.a, self.b
        sa.settings.save(sa.settings.get().changed("filters", titles=["ux designer"]), at=T1)
        sa.statuses.set(K, "Saved", at=T1)
        self.assertTrue(sync(ra).pushed)
        sync(rb)
        self.assertEqual(sb.settings.get().filters.titles, ("ux designer",))
        self.assertEqual(sb.statuses.get(K), "Saved")

    def test_same_job_changed_on_both_later_wins(self):
        (ra, sa), (rb, sb) = self.a, self.b
        self.sync_both()
        sa.statuses.set(K, "Applied", at=T1)
        sb.statuses.set(K, "Dismissed", at=T2)            # later
        sa.notes.set(K, "recruiter: Sam", at=T3)          # only on A, latest
        sync(ra)
        sync(rb)
        sync(ra)
        for store in (sa, sb):
            self.assertEqual(store.statuses.get(K), "Dismissed")
            self.assertEqual(store.notes.get(K), "recruiter: Sam")

    def test_different_files_changed_on_both_are_kept(self):
        (ra, sa), (rb, sb) = self.a, self.b
        self.sync_both()
        sa.jobs.save("Acme", {"1": {"first_seen": T1, "last_seen": T1}})
        sb.jobs.save("Beta", {"9": {"first_seen": T2, "last_seen": T2}})
        sb.settings.save(sb.settings.get().changed("app", paused=True), at=T2)
        sync(ra)
        sync(rb)
        sync(ra)
        for store in (sa, sb):
            self.assertEqual(sorted(store.jobs.companies()), ["Acme", "Beta"])
            self.assertTrue(store.settings.get().app.paused)

    def test_offline_keeps_changes_and_pushes_later(self):
        (ra, sa), _ = self.a, self.b
        offline = GitRemote(ra.folder, url=(Path(self.tmp.name) / "missing.git").as_uri())
        offline.init()
        sa.statuses.set(K, "Saved", at=T1)
        self.assertEqual(sync(offline).status, "offline")
        self.assertIsNotNone(offline.head())                 # committed locally
        ra.init()                                            # back online (correct address)
        self.assertTrue(sync(ra).pushed)
        _, sb = self.b
        sync(self.b[0])
        self.assertEqual(sb.statuses.get(K), "Saved")

    def test_history_is_linear(self):
        (ra, sa), (rb, sb) = self.a, self.b
        self.sync_both()
        sa.statuses.set(K, "Applied", at=T1)
        sb.statuses.set(job_key("Acme", "2"), "Saved", at=T2)
        sync(ra)
        sync(rb)
        merges = subprocess.run(["git", "rev-list", "--merges", "HEAD"], cwd=rb.folder, capture_output=True,
                                text=True).stdout.strip()
        self.assertEqual(merges, "")


class SyncDuringACheckTest(TwoComputers):
    """The page syncs while a check runs (a check can take hours on a computer that sleeps)."""

    def test_jobs_already_emailed_arrive_and_are_not_emailed_twice(self):
        from jobalert.app.alerts import record_alert
        from test_check_run import FakeCatalog, FakeConnectivity, FakeSource, job, run_check
        (ra, sa), (rb, sb) = self.a, self.b
        for remote, store in (self.a, self.b):
            store.settings.save(store.settings.get().changed("filters", titles=["product designer"])
                                .changed("app", email_posted_days=0).changed("scoring", low_score_threshold=0), at=T1)
        catalog, online = FakeCatalog("acme", "beta"), FakeConnectivity(True)
        run_check(sa, FakeSource({"acme": [job("acme", 1)], "beta": []}), catalog, online, now=T1)
        self.sync_both()
        site = {"acme": [job("acme", 1), job("acme", 2)], "beta": [job("beta", 7)]}
        outer = self

        class SlowSource(FakeSource):
            """While Acme is being read here, the other runner checks, emails and pushes, and the page syncs."""
            def fetch(self, company, titles, seen_urls=frozenset()):
                jobs = super().fetch(company, titles, seen_urls)
                if company.name == "acme":
                    theirs = run_check(sb, FakeSource(site), catalog, online, where="cloud", now=T2)
                    outer.assertEqual(len(record_alert(sb, theirs)["jobs"]), 2)
                    outer.assertEqual(sync(rb).status, "ok")
                    outer.assertEqual(sync(ra).status, "ok")
                    outer.assertIn("2", sa.jobs.of_company("acme"))          # in the app now, not when the check ends
                    jobs = [j for j in jobs if j.job_id == "1"]               # this computer's list was read before 2 was posted
                return jobs
        report = run_check(sa, SlowSource(site), catalog, online, now=T3)
        self.assertEqual(report.failed, {})
        self.assertTrue(sa.jobs.of_company("acme")["2"]["matched"])           # saving this check's list didn't undo it
        self.assertIsNone(record_alert(sa, report))                           # both were in the other runner's email
        self.sync_both()
        self.assertEqual(sorted(sa.jobs.of_company("acme")), ["1", "2"])
        self.assertEqual(sa.jobs.of_company("beta"), sb.jobs.of_company("beta"))


if __name__ == "__main__":
    unittest.main()


class HandoverTest(TwoComputers):
    def test_only_one_runner_per_interval(self):
        from jobalert.app.handover import claim_run
        (ra, sa), (rb, sb) = self.a, self.b
        self.assertTrue(claim_run(ra, sa, "laptop:a", 2, now=T1).run)
        later = "2026-11-01T11:00:00Z"                         # one hour later: within B's 2-hour interval
        self.assertFalse(claim_run(rb, sb, "laptop:b", 2, now=later).run)
        self.assertTrue(claim_run(rb, sb, "laptop:b", 2, now="2026-11-01T12:30:00Z").run)

    def test_competing_claims_exactly_one_wins(self):
        from jobalert.app.handover import claim_run
        (ra, sa), (rb, sb) = self.a, self.b
        self.sync_both()

        class SlowRemote(GitRemote):
            """B's push happens just after A has pushed its own claim."""
            raced = False

            def push(inner):
                if not SlowRemote.raced:
                    SlowRemote.raced = True
                    self.assertTrue(claim_run(ra, sa, "laptop:a", 2, now=T1).run)
                return super().push()
        slow_b = SlowRemote(rb.folder, url=rb.url)
        claim = claim_run(slow_b, sb, "laptop:b", 2, now=T1)
        self.assertFalse(claim.run)
        self.assertIn("laptop:a", claim.reason)
        sync(ra)
        self.assertEqual(sa.claim.get()["by"], "laptop:a")

    def test_cloud_skips_when_laptop_ran_recently(self):
        from jobalert.app.handover import claim_run
        (ra, sa), _ = self.a, self.b
        sa.runs.record("laptop", {"new": 0}, at=T1)
        self.assertFalse(claim_run(ra, sa, "cloud", 12, now="2026-11-01T20:00:00Z", laptop_window_hours=12).run)
        self.assertTrue(claim_run(ra, sa, "cloud", 12, now="2026-11-02T03:00:00Z", laptop_window_hours=12).run)

    def test_finished_cloud_check_does_not_hold_the_computer_back(self):
        from jobalert.app.handover import claim_run
        (ra, sa), _ = self.a, self.b
        sa.claim.set(T1, "cloud")
        soon = "2026-11-01T10:20:00Z"
        self.assertFalse(claim_run(ra, sa, "laptop:a", 2, now=soon).run)        # the cloud is still checking
        sa.runs.record("cloud", {"status": "ok"}, at="2026-11-01T10:00:05Z")
        self.assertTrue(claim_run(ra, sa, "laptop:a", 2, now=soon).run)         # it finished: the Mac checks Workday

    def test_paused_never_runs(self):
        from jobalert.app.handover import claim_run
        (ra, sa), _ = self.a, self.b
        sa.settings.save(sa.settings.get().changed("app", paused=True))
        self.assertEqual(claim_run(ra, sa, "laptop:a", 2, now=T1).reason, "paused")


def alert(at, where, jobs, low=()):
    return {"id": f"{at.replace('-', '').replace(':', '')}-{where}", "at": at, "where": where,
            "new_count": len(jobs), "low_score_count": len(low), "jobs": list(jobs), "low_jobs": list(low),
            "top": [{"key": k, "title": k, "url": f"https://x/{k}"} for k in jobs], "broken": [], "skipped_in_cloud": []}


class DuplicateEmailTest(TwoComputers):
    """A computer couldn't push its alert; another runner then emailed the same jobs. When the
    first computer's alert finally goes up, it must not email those jobs again."""

    def test_jobs_already_emailed_are_dropped(self):
        (ra, sa), (rb, sb) = self.a, self.b
        sync(ra), sync(rb)
        sa.alerts.save(alert(T1, "laptop", ["Acme/1", "Acme/2"], low=["Acme/9"]))   # not pushed yet
        sb.alerts.save(alert(T2, "cloud", ["Acme/1"], low=["Acme/9"]))
        self.assertTrue(sync(rb).pushed)
        self.assertTrue(sync(ra).pushed)
        sync(rb)
        mine = {a["where"]: a for a in sb.alerts.all()}
        self.assertEqual((mine["laptop"]["jobs"], mine["laptop"]["new_count"], mine["laptop"]["low_score_count"]),
                         (["Acme/2"], 1, 0))
        self.assertEqual([j["key"] for j in mine["laptop"]["top"]], ["Acme/2"])
        self.assertEqual(mine["cloud"]["jobs"], ["Acme/1"])                       # the one already sent is untouched

    def test_alert_with_nothing_new_is_not_sent(self):
        (ra, sa), (rb, sb) = self.a, self.b
        sync(ra), sync(rb)
        sa.alerts.save(alert(T1, "laptop", ["Acme/1"]))
        sb.alerts.save(alert(T2, "cloud", ["Acme/1", "Acme/2"]))
        sync(rb), sync(ra), sync(rb)
        for store in (sa, sb):
            self.assertEqual([a["where"] for a in store.alerts.all()], ["cloud"])

    def test_alerts_already_on_github_are_never_changed(self):
        (ra, sa), (rb, sb) = self.a, self.b
        sa.alerts.save(alert(T1, "laptop", ["Acme/1"]))
        sync(ra), sync(rb)
        sb.alerts.save(alert(T2, "laptop", ["Acme/1"]))              # e.g. a job that came back
        sync(rb), sync(ra)
        self.assertEqual(len(sa.alerts.all()), 2)

    def test_older_alerts_are_matched_by_url(self):
        (ra, sa), (rb, sb) = self.a, self.b
        sync(ra), sync(rb)
        sa.alerts.save(alert(T1, "laptop", ["Acme/1", "Acme/2"]))
        old = alert(T2, "cloud", ["Acme/1"])
        del old["jobs"], old["low_jobs"], old["top"][0]["key"]
        sb.alerts.save(old)
        sync(rb), sync(ra)
        self.assertEqual([a["jobs"] for a in sa.alerts.all() if a["where"] == "laptop"], [["Acme/2"]])


class StrayFilesTest(TwoComputers):
    def test_only_data_files_are_committed(self):
        (ra, sa), _ = self.a, self.b
        sa.statuses.set(K, "Saved", at=T1)
        (ra.folder / "build").mkdir()
        (ra.folder / "build" / "junk.py").write_text("x")
        (ra.folder / "notes-to-self.txt").write_text("x")
        sync(ra)
        files = subprocess.run(["git", "ls-tree", "-r", "--name-only", "main"], cwd=self.repo, capture_output=True,
                               text=True).stdout.split()
        self.assertIn("statuses.json", files)
        self.assertFalse([f for f in files if f.startswith("build/") or f == "notes-to-self.txt"])


class SyncRecordTest(TwoComputers):
    """'Synced' means GitHub has all of this computer's changes; repeated failures are told."""

    def setUp(self):
        super().setUp()
        from jobalert.app import sync as module
        self.module, self.pause = module, module.PAUSE
        module.PAUSE = (0, 0)

    def tearDown(self):
        self.module.PAUSE = self.pause
        super().tearDown()

    def test_ok_sync_is_recorded_even_with_nothing_to_send(self):
        from jobalert.app.sync import sync_problem, sync_record
        ra, _ = self.a
        sync(ra)
        first = sync_record(ra.folder)["ok_at"]
        self.assertTrue(first)
        self.assertEqual(sync(ra).status, "ok")          # nothing new either way
        self.assertGreaterEqual(sync_record(ra.folder)["ok_at"], first)
        self.assertEqual(sync_problem(ra.folder), "")

    def test_failed_pushes_warn_after_three(self):
        from jobalert.adapters.git_remote import PushResult
        from jobalert.app.sync import sync_problem, sync_record
        ra, sa = self.a
        sync(ra)
        ok_at = sync_record(ra.folder)["ok_at"]

        class Refusing(GitRemote):
            def push(inner):
                return PushResult("failed", "permission denied")
        bad = Refusing(ra.folder, url=ra.url)
        for n in range(3):
            sa.notes.set(K, f"note {n}")
            self.assertEqual(sync(bad).status, "failed")
            self.assertEqual(bool(sync_problem(ra.folder)), n == 2)
        rec = sync_record(ra.folder)
        self.assertEqual((rec["ok_at"], rec["fails"]), (ok_at, 3))        # 'Synced' doesn't move
        self.assertIn("permission denied", rec["recent"][-1]["detail"])
        self.assertEqual(sync(ra).status, "ok")                            # works again: warning gone
        self.assertEqual(sync_problem(ra.folder), "")
        self.assertEqual(len(sync_record(ra.folder)["recent"]), 3)         # still listed in Activity

    def test_offline_warns_only_after_a_day(self):
        from jobalert.app.sync import sync_problem
        ra, sa = self.a
        sync(ra)
        offline = GitRemote(ra.folder, url=(Path(self.tmp.name) / "missing.git").as_uri())
        offline.init()
        for _ in range(5):
            self.assertEqual(sync(offline).status, "offline")
        self.assertEqual(sync_problem(ra.folder), "")
        later = "2099-01-01T00:00:00Z"
        self.assertIn("couldn't be reached", sync_problem(ra.folder, now=later))

    def test_refused_push_waits_then_retries(self):
        from jobalert.adapters.git_remote import PushResult
        ra, _ = self.a
        sync(ra)
        waits = []
        self.module._wait, real = waits.append, self.module._wait
        try:
            class Busy(GitRemote):
                n = 0

                def push(inner):
                    Busy.n += 1
                    return PushResult("rejected", "fetch first") if Busy.n < 3 else super().push()
            self.assertEqual(sync(Busy(ra.folder, url=ra.url)).status, "ok")
        finally:
            self.module._wait = real
        self.assertEqual(len(waits), 2)
