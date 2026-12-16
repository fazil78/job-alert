"""Tests for the check run (jobalert/app/check_run.py), with fake adapters: no network.

The fakes implement the ports in jobalert/ports.py, which is what makes the run testable."""
import dataclasses
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.storage import Store  # noqa: E402
from jobalert.app import run_check  # noqa: E402
from jobalert.app.check_run import filters_mark  # noqa: E402
from jobalert.domain import CompanySource, Job  # noqa: E402
from jobalert.core.health import CompanyHealth  # noqa: E402
from jobalert.domain.errors import RateLimited  # noqa: E402
from jobalert.app import check_run as check_run_module  # noqa: E402

check_run_module.RETRY_PAUSE = 0      # no waiting before the second try

DAY1, DAY2, DAY3, DAY4 = (f"2026-11-0{d}T10:00:00Z" for d in (1, 2, 3, 4))
GOOD_DESC = "4+ years of experience in B2B payments design."


def job(company, i, title="Product Designer", desc=GOOD_DESC, locs=("Austin, TX",)):
    return Job(company, str(i), title, f"https://{company}.example/{i}", locs, "", desc)


class FakeSource:
    """JobSource: per-company job lists, errors, and descriptions served separately."""

    def __init__(self, jobs=None, errors=None, descriptions=None):
        self.jobs, self.errors, self.descriptions = jobs or {}, errors or {}, descriptions or {}
        self.description_calls = []

    def fetch(self, company, titles, seen_urls=frozenset()):
        if company.name in self.errors:
            raise self.errors[company.name]
        return [j for j in self.jobs.get(company.name, []) if any(t in j.title.lower() for t in titles)]

    def description(self, company, job):
        self.description_calls.append(job.job_id)
        return self.descriptions.get(job.job_id, "")

    def about(self, company, job):
        self.place_calls = getattr(self, "place_calls", 0) + 1
        return {"locations": getattr(self, "places", {}).get(job.job_id, []),
                "posted": getattr(self, "posted", {}).get(job.job_id, "")}


class FakeCatalog:
    def __init__(self, *names, shared=False):
        self.list = [CompanySource(n, "fake", "" if shared else n, ("Finance & fintech",)) for n in names]

    def companies(self):
        return self.list


class FakeConnectivity:
    def __init__(self, online=True):
        self._online = online

    def online(self):
        return self._online


class CheckRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        s = self.store.settings.get().changed("filters", titles=["product designer"])
        self.store.settings.save(s.changed("scoring", fit_words=["B2B", "payments"],
                                           industries=["Finance & fintech"]))

    def tearDown(self):
        self.tmp.cleanup()

    def run_(self, source, catalog, now, online=True):
        return run_check(self.store, source, catalog, FakeConnectivity(online), now=now)

    def test_first_run_finds_matches_second_finds_nothing_new(self):
        source = FakeSource({"acme": [job("acme", 1), job("acme", 2, "Software Engineer")]})
        r1 = self.run_(source, FakeCatalog("acme"), DAY1)
        self.assertEqual([s.job.job_id for s in r1.new_matches], ["1"])
        self.assertEqual(r1.first_fetch, ["acme"])
        self.assertGreater(r1.new_matches[0].score, 0)
        r2 = self.run_(source, FakeCatalog("acme"), DAY2)
        self.assertEqual(r2.new_matches, [])
        rec = self.store.jobs.of_company("acme")["1"]
        self.assertTrue(rec["matched"])
        self.assertIn("score_why", rec)                                   # details: breakdown and number
        self.assertIn(rec["fit_label"], ("Strong fit", "Good fit", "Fair fit"))   # lists: the label
        self.assertTrue(rec["fit_reason"].startswith("Matches "))
        self.assertTrue(any("title matches" in r for r in rec["filter_reasons"]))
        from jobalert.app import rescore
        rescore(self.store, now=DAY2)                                      # re-scoring keeps the filter reasons
        self.assertTrue(any("title matches" in r for r in self.store.jobs.of_company("acme")["1"]["score_why"]))
        self.assertEqual(self.store.descriptions.get("acme", "1"), GOOD_DESC)
        self.assertEqual(self.store.runs.get()["history"][-1]["new"], 0)
        last = self.store.runs.get()["history"][-1]
        self.assertEqual((last["at"], last["finished"]), (DAY2, r2.finished))    # started, and finished (shown)
        self.assertGreaterEqual(last["finished"], last["at"])

    def test_first_job_of_an_already_checked_company_is_not_labeled_new_company(self):
        r1 = self.run_(FakeSource({"acme": []}), FakeCatalog("acme"), DAY1)
        self.assertEqual(r1.first_fetch, ["acme"])                 # read for the first time, no jobs
        r2 = self.run_(FakeSource({"acme": [job("acme", 1)]}), FakeCatalog("acme"), DAY2)
        self.assertEqual(r2.first_fetch, [])
        self.assertEqual(len(r2.new_matches), 1)
        self.assertFalse(self.store.jobs.of_company("acme")["1"]["shown_because_new_company"])

    def test_failed_or_skipped_first_check_still_counts_as_new_company_later(self):
        for error in (ValueError("down"), RateLimited("429")):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as d:
                store = Store(d)
                store.settings.save(store.settings.get().changed("filters", titles=["product designer"]))
                catalog, net = FakeCatalog("acme", "beta", "gamma"), FakeConnectivity()
                run_check(store, FakeSource(errors={"acme": error}), catalog, net, now=DAY1)
                r = run_check(store, FakeSource({"acme": [job("acme", 1)]}), catalog, net, now=DAY2)
                self.assertEqual(r.first_fetch, ["acme"])
                self.assertTrue(store.jobs.of_company("acme")["1"]["shown_because_new_company"])

    def test_description_fetched_only_for_new_title_matches(self):
        source = FakeSource({"acme": [job("acme", 1, desc=""), job("acme", 2, "Software Engineer", desc="")]},
                            descriptions={"1": GOOD_DESC})
        r = self.run_(source, FakeCatalog("acme"), DAY1)
        self.assertEqual(source.description_calls, ["1"])
        self.assertEqual(r.new_matches[0].filtered.years, (4, None))
        self.run_(source, FakeCatalog("acme"), DAY2)
        self.assertEqual(source.description_calls, ["1"])          # not fetched again

    def test_edited_title_is_judged_again(self):
        """Nike, Dec 2026: "... Product Design, ..." became "... Product Designer, ..." hours later."""
        class All(FakeSource):              # a board whose search also returns other titles
            def fetch(self, company, titles, seen_urls=frozenset()):
                return self.jobs[company.name]
        source = All({"acme": [job("acme", 1, "Digital Product Design, Stores"), job("acme", 2, "Engineer")]})
        self.assertEqual(self.run_(source, FakeCatalog("acme"), DAY1).new_matches, [])
        source.jobs["acme"] = [job("acme", 1, "Digital Product Designer, Strategy"), job("acme", 2, "Engineer")]
        r = self.run_(source, FakeCatalog("acme"), DAY2)
        self.assertEqual([s.job.job_id for s in r.new_matches], ["1"])
        rec = self.store.jobs.of_company("acme")["1"]
        self.assertEqual((rec["first_seen"], rec["matched_at"], rec["matched_why"]), (DAY1, DAY2, "title"))
        self.assertEqual(self.run_(source, FakeCatalog("acme"), DAY3).new_matches, [])      # only once

    def test_titles_edited_before_0_2_20_are_judged_once(self):
        source = FakeSource({"acme": [job("acme", 1)]})
        self.run_(source, FakeCatalog("acme"), DAY1)
        mark = filters_mark(self.store.settings.get().filters).split(".")[0]
        recs = self.store.jobs.of_company("acme")
        recs["1"] = {k: recs["1"][k] for k in ("first_seen", "last_seen", "title", "url")} | {"judged": mark}
        self.store.jobs.save("acme", recs)
        self.assertEqual(len(self.run_(source, FakeCatalog("acme"), DAY2).new_matches), 1)
        self.assertEqual(self.store.jobs.of_company("acme")["1"]["matched_why"], "title")

    def test_job_let_in_by_new_settings_says_so(self):
        source = FakeSource({"acme": [job("acme", 1, desc="12+ years of experience in design.")]})
        self.assertEqual(self.run_(source, FakeCatalog("acme"), DAY1).new_matches, [])
        old = self.store.settings.get()
        self.store.settings.save(old.changed("filters", experience_years=(3, 15)))
        self.assertEqual(len(self.run_(source, FakeCatalog("acme"), DAY2).new_matches), 1)
        self.assertEqual(self.store.jobs.of_company("acme")["1"]["matched_why"], "search")

    def test_missing_places_are_looked_up_once(self):
        listed = [job("acme", 1, locs=()), job("acme", 2, locs=())]
        source = FakeSource({"acme": listed})
        self.run_(source, FakeCatalog("acme"), DAY1)                    # nothing found: both kept
        self.assertTrue(self.store.jobs.of_company("acme")["1"]["matched"])
        source.places = {"1": ["Mumbai"], "2": ["Austin, TX"]}
        self.run_(source, FakeCatalog("acme"), DAY2)                    # stored jobs are filled in and re-judged
        recs = self.store.jobs.of_company("acme")
        self.assertEqual((recs["1"]["matched"], recs["1"]["locations"]), (False, ["Mumbai"]))
        self.assertEqual((recs["2"]["matched"], recs["2"]["locations"]), (True, ["Austin, TX"]))
        calls = source.place_calls
        self.run_(source, FakeCatalog("acme"), DAY3)
        self.assertEqual(source.place_calls, calls)
        source.jobs["acme"] = listed + [job("acme", 3, locs=())]
        self.assertEqual(recs["2"].get("posted", ""), "")
        source.places["3"] = ["Pune"]
        r = self.run_(source, FakeCatalog("acme"), DAY4)                # a new job abroad never shows up
        self.assertEqual(r.new_matches, [])

    def test_posted_date_from_the_job_page(self):
        source = FakeSource({"acme": [job("acme", 1)]})
        source.posted = {"1": "2026-10-30"}
        self.run_(source, FakeCatalog("acme"), DAY1)
        self.assertEqual(self.store.jobs.of_company("acme")["1"]["posted"], "2026-10-30")

    def test_filters_drop_and_low_scores_split(self):
        self.store.settings.save(self.store.settings.get().changed("scoring", low_score_threshold=6))
        source = FakeSource({"acme": [job("acme", 1, locs=("London, UK",)),             # dropped: location
                                      job("acme", 2, desc="4+ years of experience."),   # kept: industry only (4)
                                      job("acme", 3)]})                                 # kept: B2B + payments + industry
        r = self.run_(source, FakeCatalog("acme"), DAY1)
        self.assertEqual([s.job.job_id for s in r.new_matches], ["3"])
        self.assertEqual([s.job.job_id for s in r.low_score], ["2"])
        self.assertNotIn("matched", self.store.jobs.of_company("acme")["1"])

    def test_failed_company_gets_a_second_try(self):
        class Wobbly(FakeSource):              # fails the first time it's asked
            tries = 0
            def fetch(self, company, titles, seen_urls=frozenset()):
                if company.name == "acme":
                    self.tries += 1
                    if self.tries == 1:
                        raise requests.ConnectionError("reset")
                return super().fetch(company, titles, seen_urls)
        source = Wobbly({"acme": [job("acme", 1)], "beta": [job("beta", 2)]})
        r = self.run_(source, FakeCatalog("acme", "beta"), DAY1)
        self.assertEqual((source.tries, r.failed, r.recovered, r.checked, len(r.new_matches)), (2, {}, 1, 2, 2))
        self.assertEqual(self.store.companies.states()["acme"]["failed_days"], [])
        self.assertNotIn("failed_why", r.summary())

    def test_why_companies_failed(self):
        def http_error(code):
            e = requests.HTTPError(f"{code} error")
            e.response = requests.Response()
            e.response.status_code = code
            return e
        good = [f"good{i}" for i in range(9)]
        names = ["w1", "w2", "w3", "solo", "gone"]
        catalog = FakeCatalog(*good, *names)
        catalog.list = [dataclasses.replace(c, source="workday") if c.name.startswith("w") else c for c in catalog.list]
        errors = {**{w: http_error(503) for w in ("w1", "w2", "w3")}, "solo": requests.Timeout("slow"), "gone": http_error(404)}
        s = self.run_(FakeSource({g: [job(g, 1)] for g in good}, errors=errors), catalog, DAY1).summary()
        self.assertEqual(s["failed"], 5)
        self.assertEqual([(g["why"], g.get("board"), g["names"]) for g in s["failed_why"]],
                         [("down", "workday", ["w1", "w2", "w3"]), ("gone", None, ["gone"]), ("slow", None, ["solo"])])
        self.assertIn("503", s["failed_why"][0]["error"])

    def test_failure_while_the_computer_slept(self):
        clock = iter(range(0, 100000, 3600))                        # the clock jumps an hour; awake time doesn't
        with mock.patch.object(check_run_module.time, "time", lambda: next(clock)):
            r = self.run_(FakeSource({"beta": [job("beta", 1)], "gamma": []}, errors={"acme": requests.ConnectionError("x")}),
                          FakeCatalog("acme", "beta", "gamma"), DAY1)
        self.assertEqual(r.summary()["failed_why"][0]["why"], "asleep")

    def test_rate_limited_is_skipped_not_failed(self):
        source = FakeSource(errors={"acme": RateLimited("429")})
        r = self.run_(source, FakeCatalog("acme", "beta"), DAY1)
        self.assertEqual(r.skipped, ["acme"])
        self.assertEqual(r.failed, {})

    def test_refused_companies_get_a_second_try_and_go_first_next_time(self):
        class Busy(FakeSource):
            asked, refuse = [], 1

            def fetch(self, company, titles, seen_urls=frozenset()):
                Busy.asked.append(company.name)
                if company.name in ("wa", "wb") and Busy.asked.count(company.name) <= (99 if company.name == "wb" else 1):
                    raise RateLimited("429")
                return super().fetch(company, titles, seen_urls)
        catalog = FakeCatalog("acme", "wa", "wb", "wc")
        catalog.list = [dataclasses.replace(c, source="workday") if c.name.startswith("w") else c for c in catalog.list]
        r = self.run_(Busy({"wa": [job("wa", 1)]}), catalog, DAY1)
        self.assertEqual((r.skipped, r.recovered, r.failed), (["wb"], 1, {}))
        self.assertEqual([s.job.company for s in r.new_matches], ["wa"])
        self.assertEqual(r.summary()["skipped_why"], [{"board": "workday", "names": ["wb"]}])
        Busy.asked.clear()
        with mock.patch.object(check_run_module, "WORKERS", 1):
            self.run_(Busy(), catalog, DAY2)
        self.assertEqual([n for n in Busy.asked if n.startswith("w")][0], "wb")          # unread the longest
        for d in (DAY3, DAY4):
            r = self.run_(Busy(), catalog, d)
        states = self.store.companies.states()
        self.assertTrue(CompanyHealth.from_dict(states["wb"]).unread)
        self.assertEqual(r.broken, [])                                                  # not a failure, not in emails

    def test_a_failed_recheck_says_so_and_counts_nothing(self):
        source = FakeSource(errors={"acme": requests.Timeout("slow")})
        r = run_check(self.store, source, FakeCatalog("acme", "beta"), FakeConnectivity(True), now=DAY1, only=["acme"])
        self.assertEqual((r.status, r.failed_why), ("ok", {"acme": ("slow", "fake")}))      # not "no internet"
        self.assertEqual(self.store.companies.states().get("acme", {}).get("failed_days", []), [])

    def test_broken_after_three_days(self):
        source = FakeSource({"beta": [], "gamma": []}, errors={"acme": ValueError("site changed")})
        catalog = FakeCatalog("acme", "beta", "gamma")
        for d in (DAY1, DAY2):
            self.assertEqual(self.run_(source, catalog, d).broken, [])
        r = self.run_(source, catalog, DAY3)
        self.assertEqual(r.broken, ["acme"])
        self.assertIn("site changed", r.failed["acme"])
        # moved to Check yourself (no longer in the checked list): no longer reported as broken
        self.assertEqual(self.run_(source, FakeCatalog("beta", "gamma"), DAY4).broken, [])

    def test_recheck_one_company_is_a_check_of_just_that_one(self):
        """The Re-check button: everything a check does, for one company, without moving the schedule."""
        source = FakeSource({"acme": [job("acme", 1)], "beta": [job("beta", 2)]}, errors={"gamma": ValueError("down")})
        catalog = FakeCatalog("acme", "beta", "gamma")
        for d in (DAY1, DAY2, DAY3):
            self.run_(source, catalog, d)
        self.assertEqual(self.run_(source, catalog, DAY3).broken, ["gamma"])
        source.jobs["acme"].append(job("acme", 3))
        source.jobs["beta"].append(job("beta", 4))
        del source.errors["gamma"]
        source.jobs["gamma"] = [job("gamma", 5)]
        r = run_check(self.store, source, catalog, FakeConnectivity(True), now=DAY4, only=["acme", "gamma"])
        self.assertEqual(r.checked, 2)
        self.assertEqual(sorted(s.job.job_id for s in r.new_matches), ["3", "5"])      # not beta's 4
        self.assertEqual(r.broken, [])                                              # gamma works again
        runs = self.store.runs.get()
        self.assertEqual(runs["last_laptop"], DAY3)                                 # the schedule isn't moved
        self.assertEqual(runs["history"][-1]["only"], ["acme", "gamma"])
        self.assertEqual([s.job.job_id for s in self.run_(source, catalog, DAY4).new_matches], ["4"])

    def test_connection_failure_counts_nothing(self):
        source = FakeSource(errors={n: ConnectionError("down") for n in ("acme", "beta", "gamma")})
        catalog = FakeCatalog("acme", "beta", "gamma")
        for d in (DAY1, DAY2, DAY3, DAY4):
            r = self.run_(source, catalog, d)
        self.assertEqual(r.status, "connection_failure")
        self.assertEqual(r.broken, [])

    def test_progress_reports_each_company(self):
        events = []
        run_check(self.store, FakeSource({"acme": [], "beta": []}), FakeCatalog("acme", "beta"), FakeConnectivity(),
                  now=DAY1, progress=lambda done, total, company, outcome, running, secs: events.append((done, total)))
        self.assertEqual(sorted(events), [(1, 2), (2, 2)])

    def test_shared_source_fetched_once(self):
        catalog = FakeCatalog("amazon", "aws", shared=True)   # both use the same source
        r = self.run_(FakeSource({"amazon": [job("amazon", 1)], "aws": [job("aws", 1)]}), catalog, DAY1)
        self.assertEqual(r.checked, 1)

    def test_cloud_stops_asking_workday_after_a_refusal(self):
        class Refusing(FakeSource):
            calls = 0

            def fetch(self, company, titles, seen_urls=frozenset()):
                Refusing.calls += 1
                raise RateLimited("429")
        catalog = FakeCatalog(*[f"w{i}" for i in range(40)])
        catalog.list = [CompanySource(c.name, "workday", c.detail) for c in catalog.list]
        r = run_check(self.store, Refusing(), catalog, FakeConnectivity(), where="cloud", now=DAY1)
        self.assertEqual(len(r.skipped), 40)
        self.assertLess(Refusing.calls, 20)
        self.assertEqual((r.status, r.failed, r.broken), ("ok", {}, []))
        self.assertEqual(len(self.store.runs.get()["history"][-1]["skipped_names"]), 40)

    def test_offline_and_paused(self):
        self.assertEqual(self.run_(FakeSource(), FakeCatalog("acme"), DAY1, online=False).status, "offline")
        self.store.settings.save(self.store.settings.get().changed("app", paused=True))
        self.assertEqual(self.run_(FakeSource(), FakeCatalog("acme"), DAY1).status, "paused")

    def test_excluded_and_defunct_companies(self):
        self.store.companies.change(lambda c: c["excluded"].append("beta"))
        self.store.companies.save_states({"acme": {"defunct": True}})
        source = FakeSource({"acme": [job("acme", 1)], "beta": [job("beta", 1)]})
        r = self.run_(source, FakeCatalog("acme", "beta"), DAY1)
        self.assertEqual(r.checked, 1)                             # beta excluded
        self.assertEqual(r.returned, ["acme"])                     # defunct acme works again: back automatically
        self.assertEqual([s.job.company for s in r.new_matches], ["acme"])

    def test_defunct_company_still_failing_stays_out(self):
        self.store.companies.save_states({"acme": {"defunct": True}})
        source = FakeSource({"beta": [], "gamma": []}, errors={"acme": ValueError("gone")})
        r = self.run_(source, FakeCatalog("acme", "beta", "gamma"), DAY1)
        self.assertTrue(self.store.companies.states()["acme"]["defunct"])
        self.assertEqual(r.returned, [])


if __name__ == "__main__":
    unittest.main()
