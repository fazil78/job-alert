"""Tests for the weekly quiet-company check and board detection (no network)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_check_run import FakeCatalog, FakeConnectivity, FakeSource, job  # noqa: E402
from jobalert.adapters import board_finder  # noqa: E402
from jobalert.adapters.readers.detection import candidates  # noqa: E402
from jobalert.adapters.storage import Store  # noqa: E402
from jobalert.app import quiet_check, run_check  # noqa: E402
from jobalert.domain import CompanySource, Job  # noqa: E402
from jobalert.app import check_run as _check_run  # noqa: E402

_check_run.RETRY_PAUSE = 0      # no waiting before the second try

NOW = "2026-11-30T10:00:00Z"


class FakeFinder:
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def find(self, company):
        self.asked.append(company.name)
        a = self.answers.get(company.name, "same")
        if a == "same":
            return company
        return None if a is None else CompanySource(company.name, a[0], a[1])


class QuietCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.store.settings.save(self.store.settings.get().changed("filters", titles=["product designer"]))
        quiet = {"last_ok": NOW, "last_new": "2026-11-01T10:00:00Z"}        # no new job for 29 days
        self.store.companies.save_states({"acme": dict(quiet), "beta": dict(quiet), "gamma": dict(quiet),
                                          "busy": {"last_ok": NOW, "last_new": NOW}})

        self.src = FakeSource({"gamma": [job("gamma", 1)]})            # gamma's current board still works

    def tearDown(self):
        self.tmp.cleanup()

    def test_moved_needs_reader_unchanged(self):
        finder = FakeFinder({"acme": ("greenhouse", "acme"), "beta": None, "gamma": None})
        r = quiet_check(self.store, FakeCatalog("acme", "beta", "gamma", "busy"), finder, self.src, now=NOW)
        self.assertEqual(sorted(finder.asked), ["acme", "beta", "gamma"])          # busy isn't quiet
        self.assertEqual(r.moved, {"acme": "greenhouse acme"})
        self.assertEqual(r.needs_reader, ["beta"])
        self.assertEqual(r.unchanged, ["gamma"])           # page showed no board, but its board still works
        states = self.store.companies.states()
        self.assertTrue(states["beta"]["needs_reader"])
        self.assertEqual(states["gamma"]["last_quiet_check"], NOW)
        # checked this week: not due again until RECHECK_DAYS have passed
        self.assertEqual(quiet_check(self.store, FakeCatalog("acme", "beta", "gamma"), FakeFinder({}), self.src, now=NOW).checked, [])

    def test_moved_board_is_used_by_the_next_run(self):
        quiet_check(self.store, FakeCatalog("acme"), FakeFinder({"acme": ("fake", "new-board")}), self.src, now=NOW)

        class BoardSource(FakeSource):
            def fetch(self, company, titles, seen_urls=frozenset()):
                self.used = company.detail
                return [job("acme", 1)]
        src = BoardSource()
        run_check(self.store, src, FakeCatalog("acme"), FakeConnectivity(), now=NOW)
        self.assertEqual(src.used, "new-board")

    def test_rate_limited_is_retried_next_week(self):
        from jobalert.domain.errors import RateLimited

        class Limited:
            def find(self, company):
                raise RateLimited("429")
        r = quiet_check(self.store, FakeCatalog("acme"), Limited(), self.src, now=NOW)
        self.assertEqual((r.skipped, r.checked), (["acme"], []))
        self.assertNotIn("last_quiet_check", {k for k, v in self.store.companies.states()["acme"].items() if v})

    def test_buttons(self):
        finder = FakeFinder({})
        quiet_check(self.store, FakeCatalog("acme", "busy"), finder, self.src, now=NOW, only=["busy"])
        self.assertEqual(finder.asked, ["busy"])                                     # per-company button
        finder = FakeFinder({})
        quiet_check(self.store, FakeCatalog("acme", "busy"), finder, self.src, now=NOW, everyone=True)
        self.assertEqual(sorted(finder.asked), ["acme", "busy"])                     # Full check button

    def test_recheck_clears_couldnt_be_checked_when_it_reads_again(self):
        failing = {"failed_days": ["2026-12-01", "2026-12-02", "2026-12-03"]}
        self.store.companies.save_states({"gamma": dict(failing), "acme": dict(failing)})
        src = FakeSource({"gamma": [job("gamma", 1)]}, errors={"acme": ValueError("still broken")})
        r = quiet_check(self.store, FakeCatalog("acme", "gamma"), FakeFinder({}), src, now=NOW, everyone=True)
        states = self.store.companies.states()
        self.assertEqual(r.working_again, ["gamma"])
        self.assertEqual(states["gamma"]["failed_days"], [])                 # no longer "couldn't be checked"
        self.assertEqual(len(states["acme"]["failed_days"]), 3)              # still failing: still listed
        self.assertEqual(states["gamma"]["last_ok"], NOW)                    # unchanged: its jobs are read by a full check

    def test_run_does_the_weekly_check(self):
        finder = FakeFinder({"acme": None})
        r = run_check(self.store, FakeSource({"acme": []}), FakeCatalog("acme"), FakeConnectivity(), now=NOW,
                      finder=finder)
        self.assertEqual(r.quiet.needs_reader, ["acme"])


class DetectionTest(unittest.TestCase):
    def test_board_urls(self):
        cases = {
            "https://boards.greenhouse.io/embed/job_board/js?for=triafederal": ("greenhouse", "triafederal"),
            "https://job-boards.greenhouse.io/stripe/jobs/123": ("greenhouse", "stripe"),
            "https://jobs.lever.co/zoox/abc": ("lever", "zoox"),
            "https://jobs.ashbyhq.com/openai": ("ashby", "openai"),
            "https://tti.wd1.myworkdayjobs.com/en-US/Milwaukee/job/x": ("workday", "tti/wd1/Milwaukee"),
            "https://acme.bamboohr.com/careers": ("bamboohr", {"slug": "acme"}),
            "https://recruiting2.ultipro.com/SUP1002SPRM/JobBoard/7f7ebf9e-d3a1-4d1a-83da-0de093cee244/":
                ("ukg", {"host": "recruiting2.ultipro.com", "tenant": "SUP1002SPRM",
                         "board": "7f7ebf9e-d3a1-4d1a-83da-0de093cee244"}),
        }
        for url, want in cases.items():
            self.assertIn(want, candidates(url), url)
        self.assertEqual(candidates("https://www.acme.com/about"), [])


class BoardFinderTest(unittest.TestCase):
    def test_finds_working_board_following_one_link(self):
        pages = {"https://acme.com/careers": [("https://acme.com/careers/openings", "View all jobs")],
                 "https://acme.com/careers/openings": [("https://jobs.lever.co/dead", "x"),
                                                       ("https://jobs.lever.co/acme", "Apply")]}

        def read(source, detail, query, company):
            return [Job(company, "1", "Designer", "u")] if detail == "acme" else []
        with mock.patch.object(board_finder, "page_links", lambda url: pages[url]), \
                mock.patch.object(board_finder, "read", read):
            found = board_finder.BoardFinder().find(CompanySource("Acme", "old", "x", (), "https://acme.com/careers"))
        self.assertEqual((found.source, found.detail), ("lever", "acme"))

    def test_none_without_a_readable_board(self):
        with mock.patch.object(board_finder, "page_links", lambda url: [("https://acme.com/about", "About")]):
            self.assertIsNone(board_finder.BoardFinder().find(CompanySource("Acme", "x", "y", (), "https://acme.com")))
        self.assertIsNone(board_finder.BoardFinder().find(CompanySource("Acme", "x", "y")))


if __name__ == "__main__":
    unittest.main()
