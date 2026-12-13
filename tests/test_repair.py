"""Jobs saved before a reader got better are looked at again once (app/repair.py), and the reader
fixes behind it: escaped JSON-LD tags, and Workday's full places. No network."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.readers import jsonld  # noqa: E402
from jobalert.adapters.readers.boards import workday  # noqa: E402
from jobalert.adapters.storage import Store  # noqa: E402
from jobalert.app import run_check  # noqa: E402
from jobalert.app.repair import REPAIR  # noqa: E402
from test_check_run import FakeCatalog, FakeConnectivity, FakeSource, job  # noqa: E402
from jobalert.app import check_run as _check_run  # noqa: E402

_check_run.RETRY_PAUSE = 0      # no waiting before the second try

DAY1, DAY2, DAY3 = "2026-11-01T10:00:00Z", "2026-11-02T10:00:00Z", "2026-11-03T10:00:00Z"
RUN_TOGETHER = "We are hiring. " * 60 + "4+ years of experience in B2B payments design."
SECTIONS = "About the role\n" + "We are hiring.\n" * 60 + "Requirements\n4+ years of experience in B2B payments design."


class EscapedTagTest(unittest.TestCase):
    def test_escaped_plus_in_the_script_type_is_read(self):
        html = ('<script id="js-job-posting" type="application/ld&#x2B;json">{"@type": "JobPosting", '
                '"title": "Lead UX Designer", "datePosted": "2026-11-06", "jobLocation": {"@type": "Place", '
                '"address": {"addressLocality": "Bangalore", "addressCountry": "India"}}}</script>')
        p = jsonld.job_postings(html)
        self.assertEqual((jsonld.locations(p[0]), jsonld.date_posted(p[0])), (["Bangalore, India"], "2026-11-06"))


class PlainTextTest(unittest.TestCase):
    def test_markdown_job_text_keeps_its_sections(self):
        """Autodesk's job pages send Markdown in plain text: it used to come out as one paragraph."""
        md = ("Position Overview\n\nAt Autodesk, we design.\n\n  \n\n## Responsibilities\n\n  * Partner with **PMs**\n"
              "  * Prototype &amp; test\n\n##\n\nThanks")
        self.assertEqual(jsonld.description({"description": md}),
                         "Position Overview\nAt Autodesk, we design.\nResponsibilities\n• Partner with PMs\n• Prototype & test\nThanks")

    def test_html_escaped_or_not_is_still_html(self):
        self.assertEqual(jsonld.description({"description": "&lt;p&gt;One&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Two&lt;/li&gt;&lt;/ul&gt;"}), "One\nTwo")


class WorkdayPlacesTest(unittest.TestCase):
    def test_office_name_gets_its_country_and_other_places(self):
        info = {"location": "Austin Domain 11 - HomeAway", "additionalLocations": ["Washington - Seattle Campus"],
                "jobRequisitionLocation": {"country": {"descriptor": "United States of America"}}}
        with mock.patch.dict(workday._INFO, {"u": info}):
            self.assertEqual(workday.places("u"), ["Austin Domain 11 - HomeAway, United States of America",
                                                   "Washington - Seattle Campus"])


class Source(FakeSource):
    """Job pages that now read better than when the jobs were saved."""

    def __init__(self, jobs, texts, about):
        super().__init__(jobs)
        self.texts, self.about_ = texts, about
        self.asked = []

    def description(self, company, job):
        self.asked.append(job.job_id)
        return self.texts.get(job.job_id, "")

    def about(self, company, job):
        self.asked.append(("about", job.job_id))
        return self.about_.get(job.job_id, {})


class RepairTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        s = self.store.settings.get().changed("filters", titles=["product designer"])
        self.store.settings.save(s.changed("scoring", fit_words=["B2B", "payments"], industries=["Finance & fintech"]))

    def tearDown(self):
        self.tmp.cleanup()

    def saved_by_old_version(self):
        """Two listed jobs: one run together with a place; one with no place or date."""
        jobs = {"acme": [job("acme", 1, desc=RUN_TOGETHER), job("acme", 2, desc=RUN_TOGETHER, locs=())]}
        run_check(self.store, FakeSource(jobs), FakeCatalog("acme"), FakeConnectivity(), now=DAY1)
        self.assertEqual(self.store.descriptions.get("acme", "1"), RUN_TOGETHER)
        return jobs

    def test_run_together_text_and_missing_place_are_looked_at_once(self):
        jobs = self.saved_by_old_version()
        source = Source(jobs, {"1": SECTIONS, "2": SECTIONS}, {"2": {"locations": ["Bangalore, India"], "posted": "2026-10-30"}})
        run_check(self.store, source, FakeCatalog("acme"), FakeConnectivity(), now=DAY2)
        self.assertEqual(self.store.descriptions.get("acme", "1"), SECTIONS)
        stored = self.store.jobs.of_company("acme")
        self.assertEqual((stored["2"]["locations"], stored["2"]["posted"]), (["Bangalore, India"], "2026-10-30"))
        self.assertFalse(stored["2"]["matched"])                     # now known to be outside the US
        self.assertEqual(stored["1"]["repaired"], REPAIR)
        source.asked.clear()
        run_check(self.store, source, FakeCatalog("acme"), FakeConnectivity(), now=DAY3)
        self.assertEqual(source.asked, [])                           # never again

    def test_worse_text_is_not_kept(self):
        jobs = self.saved_by_old_version()
        run_check(self.store, Source(jobs, {"1": "Short.\nText.\nOnly.\nHere."}, {}), FakeCatalog("acme"),
                  FakeConnectivity(), now=DAY2)
        self.assertEqual(self.store.descriptions.get("acme", "1"), RUN_TOGETHER)

    def test_the_cloud_does_not_repair(self):
        jobs = self.saved_by_old_version()
        source = Source(jobs, {"1": SECTIONS}, {})
        run_check(self.store, source, FakeCatalog("acme"), FakeConnectivity(), where="cloud", now=DAY2)
        self.assertEqual(self.store.descriptions.get("acme", "1"), RUN_TOGETHER)
        self.assertNotIn("repaired", self.store.jobs.of_company("acme")["1"])


if __name__ == "__main__":
    unittest.main()
