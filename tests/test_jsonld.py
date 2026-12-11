"""Tests for jobalert/readers/jsonld.py.  Run:  python3 -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.readers import jsonld  # noqa: E402

POSTING = ('{"@type": "JobPosting", "title": "Product Designer", "identifier": {"value": "42"},'
           ' "jobLocation": {"address": {"addressLocality": "Austin", "addressRegion": "TX"}},'
           ' "datePosted": "2026-11-01T00:00:00", "description": "<p>Design &amp; build</p>"}')


def page(*blocks):
    return "".join(f'<script type="application/ld+json">{b}</script>' for b in blocks)


class JsonLdTest(unittest.TestCase):
    def test_single_posting(self):
        [p] = jsonld.job_postings(page(POSTING))
        self.assertEqual(jsonld.title(p), "Product Designer")
        self.assertEqual(jsonld.posting_id(p), "42")
        self.assertEqual(jsonld.locations(p), ["Austin, TX"])
        self.assertEqual(jsonld.date_posted(p), "2026-11-01")
        self.assertEqual(jsonld.description(p), "Design & build")

    def test_graph_list_and_item_list(self):
        self.assertEqual(len(jsonld.job_postings(page(f'{{"@graph": [{POSTING}]}}'))), 1)
        self.assertEqual(len(jsonld.job_postings(page(f"[{POSTING}]"))), 1)
        item_list = f'{{"@type": "ItemList", "itemListElement": [{{"item": {POSTING}}}, {{"item": "https://x/y"}}]}}'
        self.assertEqual(len(jsonld.job_postings(page(item_list))), 1)

    def test_junk_is_ignored(self):
        self.assertEqual(jsonld.job_postings(page("not json", '"a string"', '{"@type": "Organization"}')), [])


if __name__ == "__main__":
    unittest.main()
