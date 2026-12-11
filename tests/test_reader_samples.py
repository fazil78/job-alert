"""Every reader and description fetcher, replayed against recorded real traffic (no network).

Recordings live in tests/samples/readers/<name>.json.gz and are made by
maintainer/record_samples.py. Each test re-runs the app's own fetch with the same titles and
limits as the recording and checks it returns the same jobs and description."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from http_recording import load, replaying  # noqa: E402
from jobalert.adapters.readers import ReaderJobSource, limits, reader_names  # noqa: E402
from jobalert.app.check_run import SUMMARY_CHARS  # noqa: E402
from jobalert.domain import CompanySource  # noqa: E402

SAMPLES = sorted((ROOT / "tests" / "samples" / "readers").glob("*.json.gz"))


def replay(sample):
    company = CompanySource(**{k: v for k, v in sample["company"].items() if k != "industries"})
    source = ReaderJobSource()
    with replaying(sample["exchanges"]), \
            mock.patch.multiple(limits, MAX_PAGES=1, MAX_PAGE_FETCH=3, PAUSE=0, PAGE_FETCH_PAUSE=0):
        jobs = source.fetch(company, sample["titles"])
        first = jobs[0] if jobs else None
        desc = first.description if first else ""
        if first and len(desc) < SUMMARY_CHARS:
            desc = max(desc, source.description(company, first), key=len)
    return jobs, desc


class ReaderSamplesTest(unittest.TestCase):
    def test_every_reader_has_a_recording(self):
        names = {p.name.removesuffix(".json.gz").replace("_", ".") for p in SAMPLES}
        readers = {n.split(":", 1)[1] if n.startswith("employer:") else n
                   for n in reader_names() if n != "custom reader"}
        self.assertEqual(readers - names, set())

    def test_recordings_replay_to_the_same_result(self):
        for path in SAMPLES:
            with self.subTest(sample=path.name):
                sample = load(path)
                jobs, desc = replay(sample)
                want = sample["expected"]
                self.assertEqual(len(jobs), want["count"])
                if jobs:
                    self.assertEqual(jobs[0].title, want["first_title"])
                    self.assertEqual(jobs[0].url, want["first_url"])
                    self.assertTrue(all(j.title and j.url and j.job_id for j in jobs if j.title))
                self.assertEqual(len(desc), want["description_chars"])
                self.assertNotRegex(desc, r"</(p|div|span|ul|li|h[1-6]|strong)>", "HTML left in the description")
                if want["count"]:
                    self.assertGreater(len(desc), 500, "description too short to filter on")


if __name__ == "__main__":
    unittest.main()
