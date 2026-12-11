"""US-only search at the site (readers/us_search.py), paging on Workday, and places read from job pages."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters import http  # noqa: E402
from jobalert.adapters.readers import limits, us_search  # noqa: E402
from jobalert.adapters.readers.boards import workday  # noqa: E402
from jobalert.adapters.readers.job_place import find_place, from_text  # noqa: E402
from jobalert.domain import Job  # noqa: E402

FACETS = [{"facetParameter": "locationMainGroup", "values": [
    {"facetParameter": "locationCountry", "values": [{"descriptor": "India", "id": "in"},
                                                     {"descriptor": "United States of America", "id": "us"}]}]}]


class FakeWorkday:
    def __init__(self, us=45, world=90, facets=FACETS, broken=False):
        self.us, self.world, self.facets, self.broken, self.asked = us, world, facets, broken, []

    def __call__(self, url, method="GET", json=None):
        self.asked.append(json["appliedFacets"])
        if json["appliedFacets"] and self.broken:
            raise http.requests.HTTPError("400")
        n, off = (self.us if json["appliedFacets"] else self.world), json["offset"]
        rows = [{"title": f"Designer {i}", "externalPath": f"/job/Mumbai/x_{i}", "bulletFields": [str(i)],
                 "locationsText": "2 Locations"} for i in range(off, min(off + 20, n))]
        return mock.Mock(json=lambda: {"jobPostings": rows, "total": n if not off else 0, "facets": self.facets})


class UsSearchTest(unittest.TestCase):
    def setUp(self):
        us_search.forget()
        self.addCleanup(us_search.forget)
        patch = mock.patch.object(limits, "PAUSE", 0)
        patch.start()
        self.addCleanup(patch.stop)

    def read(self, site, query="designer"):
        with mock.patch.object(workday.http, "get", site):
            return workday.read("acme/wd1/ext", query, "Acme")

    def test_us_only_and_all_pages(self):
        site = FakeWorkday()
        jobs = self.read(site)
        self.assertEqual(len(jobs), 45)                  # the total comes on page 1 only
        self.assertEqual(jobs[0].locations, ("Mumbai", "United States") if isinstance(jobs[0].locations, tuple)
                         else ["Mumbai", "United States"])
        self.assertEqual(site.asked, [{}] + [{"locationCountry": ["us"]}] * 3)
        site.asked.clear()
        self.read(site)
        self.assertEqual(site.asked, [{"locationCountry": ["us"]}] * 3)       # remembered

    def test_no_us_choice_or_broken_choice_searches_everything(self):
        self.assertEqual(len(self.read(site := FakeWorkday(facets=[]))), 90)
        self.assertEqual(len(site.asked), 5)             # nothing asked twice
        self.assertEqual(len(self.read(FakeWorkday(broken=True))), 90)

    def test_empty_query_is_never_narrowed(self):
        self.assertEqual(len(self.read(FakeWorkday(), "")), 90)

    def test_places_from_the_job(self):
        for text, want in (("Designer\nLocation\nNew York\nArea", ["New York"]),
                           ("x\nLocations : Orlando, Florida, United States of America\ny",
                            ["Orlando, Florida, United States of America"]),
                           ("Designer\nNew York, New York, United States\nApply", ["New York, New York, United States"]),
                           ("we have locations around the world\nLocation\nVaries", [])):
            self.assertEqual(from_text(text, "Designer"), want)
        job = Job("A", "1", "Designer", "https://a.wd1.myworkdayjobs.com/en-US/Ext/job/Hong-Kong/Designer_1", (), "")
        self.assertEqual(find_place("workday", job), ["Hong Kong"])


if __name__ == "__main__":
    unittest.main()
