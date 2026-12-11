"""Board readers against saved sample responses (tests/samples/): no network.

Checks that job lists are read without descriptions and that descriptions are fetched
separately, from the right address, only when asked."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jobalert.adapters import http  # noqa: E402
from jobalert.adapters.readers import read  # noqa: E402
from jobalert.adapters.readers.details import fetch_description  # noqa: E402

SAMPLES = ROOT / "tests" / "samples"


class Response:
    def __init__(self, path):
        self.text = (SAMPLES / path).read_text()

    def json(self):
        return json.loads(self.text)


def serve(routes):
    """Patch http.get / http.get_text to answer from sample files, by URL prefix."""
    def pick(url):
        for prefix, path in routes.items():
            if url.startswith(prefix):
                return path
        raise AssertionError(f"unexpected request: {url}")
    calls = []

    def get(url, **kw):
        calls.append(url)
        return Response(pick(url))

    def get_text(url, **kw):
        calls.append(url)
        return Response(pick(url)).text
    return calls, mock.patch.multiple(http, get=get, get_text=get_text)


class GreenhouseTest(unittest.TestCase):
    def test_list_has_no_descriptions_then_details(self):
        calls, patch = serve({"https://boards-api.greenhouse.io/v1/boards/stripe/jobs/": "greenhouse_job.json",
                              "https://boards-api.greenhouse.io/v1/boards/stripe/jobs": "greenhouse_list.json"})
        with patch:
            jobs = read("greenhouse", "stripe", "", "Stripe")
            self.assertEqual(len(jobs), 3)
            self.assertTrue(all(j.title and j.url and not j.description for j in jobs))
            self.assertEqual(calls, ["https://boards-api.greenhouse.io/v1/boards/stripe/jobs"])   # no content=true
            desc = fetch_description("greenhouse", "stripe", jobs[0])
        self.assertGreater(len(desc), 200)
        self.assertNotIn("<", desc)
        self.assertEqual(calls[-1], f"https://boards-api.greenhouse.io/v1/boards/stripe/jobs/{jobs[0].job_id}")


class LeverTest(unittest.TestCase):
    def test_api_list_includes_descriptions(self):
        api = [{"id": "x1", "text": "Product Designer", "hostedUrl": "https://jobs.lever.co/acme/x1",
                "categories": {"location": "NYC"}, "createdAt": 1795000000000, "descriptionPlain": "Design."}]

        class Api:
            def json(self):
                return api
        calls = []
        with mock.patch.multiple(http, get=lambda url, **kw: calls.append(url) or Api()):
            jobs = read("lever", "acme", "", "Acme")
        self.assertEqual([(j.job_id, j.description, j.locations) for j in jobs], [("x1", "Design.\n", ("NYC",))])
        self.assertEqual(calls, ["https://api.lever.co/v0/postings/acme"])


class AshbyTest(unittest.TestCase):
    def test_board_page_list_then_details(self):
        calls, patch = serve({"https://jobs.ashbyhq.com/openai/": "ashby_job.html",
                              "https://jobs.ashbyhq.com/openai": "ashby_board.html"})
        with patch:
            jobs = read("ashby", "openai", "", "OpenAI")
            self.assertEqual(len(jobs), 3)
            self.assertTrue(all(j.title and j.locations and not j.description for j in jobs))
            desc = fetch_description("ashby", "openai", jobs[0])
        self.assertGreater(len(desc), 200)
        self.assertEqual(calls[-1], f"https://jobs.ashbyhq.com/openai/{jobs[0].job_id}")

    def test_details_fall_back_to_api_when_pages_missing(self):
        from jobalert.domain import Job
        api = {"jobs": [{"id": "a1", "title": "Product Designer", "jobUrl": "u", "descriptionPlain": "Design it."}]}

        class Api:
            def json(self):
                return api

        def get_text(url, **kw):
            raise http.RequestError("404")
        with mock.patch.multiple(http, get_text=get_text, get=lambda url, **kw: Api()):
            self.assertEqual(fetch_description("ashby", "acme", Job("Acme", "a1", "Product Designer", "u")), "Design it.")


if __name__ == "__main__":
    unittest.main()


class WorkdayLocationTest(unittest.TestCase):
    def test_location_from_job_address_when_list_has_none(self):
        from jobalert.adapters.readers.boards.workday import locations_of
        self.assertEqual(locations_of("", "/job/Singapore/Service---Experience-Designer_14753488"), ["Singapore"])
        self.assertEqual(locations_of("5 Locations", "/job/Washington---Seattle/Lead-Product-Designer_JR1"),
                         ["Washington, Seattle"])
        self.assertEqual(locations_of("Austin, TX", "/job/Austin/x"), ["Austin, TX"])
        self.assertEqual(locations_of("3 Locations", ""), ["3 Locations"])

    def test_singapore_job_is_now_filtered_out(self):
        from jobalert.adapters.readers.boards.workday import locations_of
        from jobalert.core import filtering
        from jobalert.domain import Job
        config = filtering.FilterConfig(titles=("experience designer",))
        job = Job("Accenture", "1", "Service & Experience Designer", "u",
                  locations_of("", "/job/Singapore/Service---Experience-Designer_14753488"))
        self.assertFalse(filtering.check(job, config).keep)


class SitemapTitleTest(unittest.TestCase):
    def test_short_words_and_slashes_match(self):
        from jobalert.adapters.readers.generic.sitemap import _wanted
        urls = ["https://jobs.x.com/en/jobs/1/lead-ux-designer/", "https://jobs.x.com/en/jobs/2/senior-ux-ui-designer/",
                "https://jobs.x.com/en/jobs/3/network-automation-engineer/"] + \
               [f"https://jobs.x.com/en/jobs/{i}/staff-data-engineer/" for i in range(40)]
        got = _wanted([(u, "") for u in urls], ["ux designer", "ux/ui designer"])
        self.assertEqual(got, urls[:2])


class IcimsTitleTest(unittest.TestCase):
    def test_title_is_the_heading_not_the_hidden_label(self):
        html = ('<a href="https://c.icims.com/jobs/25/ux-designer/job?in_iframe=1" class="x" title="25 - UX Designer">'
                '<span class="sr-only field-label">Title</span> <h3 > UX &amp; Product Designer</h3> </a>')
        pages = [html, ""]
        with mock.patch.object(http, "get", lambda url, **kw: mock.Mock(text=pages.pop(0))):
            jobs = read("icims", '{"slug": "c"}', "", "C")
        self.assertEqual([j.title for j in jobs], ["UX & Product Designer"])
