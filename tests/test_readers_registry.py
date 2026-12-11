"""Tests for the reader registry (no network).  Run:  python3 -m unittest discover -s tests -v"""
import csv
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jobalert.adapters import readers  # noqa: E402
from jobalert.adapters.readers import registry  # noqa: E402
from jobalert.domain import CompanySource  # noqa: E402


def fake(fn, searches=True, all_titles=False):
    """A registry entry for a test reader."""
    return registry._Entry(fn, searches, False, all_titles)


class RegistryTest(unittest.TestCase):
    def test_config_parsing(self):
        self.assertEqual(registry.parse_config("stripe"), "stripe")
        self.assertEqual(registry.parse_config(' {"host": "x"} '), {"host": "x"})

    def test_unknown_source(self):
        with self.assertRaises(ValueError):
            readers.read("nope", "x", "")

    def test_duplicate_name_refused(self):
        with self.assertRaises(ValueError):
            registry.reader("greenhouse")(lambda *a: [])

    def test_read_dispatches_with_parsed_config(self):
        seen = {}
        with mock.patch.dict(registry._READERS, {"fake": fake(lambda cfg, q, c: seen.update(cfg=cfg, q=q, c=c) or [])}):
            readers.read("fake", '{"slug": "a"}', "designer", "Acme")
        self.assertEqual(seen, {"cfg": {"slug": "a"}, "q": "designer", "c": "Acme"})

    def test_custom_reader_dispatches_to_employer(self):
        with mock.patch.dict(registry._READERS, {"employer:amazon": fake(lambda cfg, q, c: ["ok", q])}):
            self.assertEqual(readers.read("custom reader", "amazon", "designer"), ["ok", "designer"])

    def test_job_source_port(self):
        from jobalert.domain import Job
        seen = []
        with mock.patch.dict(registry._READERS, {"fake": fake(lambda cfg, q, c: seen.append((cfg, q, c)) or
                                                              [Job(c, "1", "UX Designer", "u")], searches=False)}):
            out = readers.ReaderJobSource().fetch(CompanySource("Acme", "fake", "slug"), ["ux designer", "designer"])
        self.assertEqual(seen, [("slug", "", "Acme")])         # a list-all reader is called once, with ""
        self.assertEqual([j.company for j in out], ["Acme"])

    def test_read_titles_strategies(self):
        from jobalert.domain import Job
        calls = []

        def fn(cfg, q, c):
            calls.append(q)
            return [Job(c, "1", "Product Designer", "u"), Job(c, str(len(calls) + 1), "UX Designer", "u")]
        titles = ["product designer", "ux designer"]
        with mock.patch.dict(registry._READERS, {"s": fake(fn), "l": fake(fn, searches=False),
                                                 "a": fake(fn, all_titles=True)}):
            self.assertEqual(len(registry.read_titles("s", "", titles, "A")), 3)   # job 1 deduplicated
            self.assertEqual(calls, titles)
            calls.clear()
            registry.read_titles("l", "", titles, "A")
            self.assertEqual(calls, [""])
            calls.clear()
            registry.read_titles("a", "", titles, "A")
            self.assertEqual(calls, [titles])

    def test_list_all_readers_are_marked(self):
        for name in ("greenhouse", "lever", "ashby", "page"):
            self.assertFalse(registry.searches(name), name)
        for name in ("workday", "oracle", "smartrecruiters", "employer:google"):
            self.assertTrue(registry.searches(name), name)

    def test_every_ready_source_has_a_reader(self):
        rows = list(csv.DictReader(open(ROOT / "jobalert" / "adapters" / "catalog" / "shared_list.csv")))   # the list the app ships
        sources = {r["source"] for r in rows if r["status"] == "ready"}
        details = {r["source_detail"] for r in rows if r["source"] == "custom reader"}
        self.assertEqual(sources - set(readers.reader_names()), set())
        self.assertEqual({f"employer:{d}" for d in details} - set(readers.reader_names()), set())


if __name__ == "__main__":
    unittest.main()
