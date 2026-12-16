"""Slowing down when a site says "too many requests" (adapters/pace.py), against a made-up site."""
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jobalert.adapters import http, pace  # noqa: E402
from jobalert.domain.errors import RateLimited  # noqa: E402


class Answer:
    headers = {}

    def __init__(self, code): self.status_code = code      # noqa: E704
    def raise_for_status(self): pass                       # noqa: E704


class PaceTest(unittest.TestCase):
    def setUp(self):
        pace.forget()
        self.addCleanup(pace.forget)
        for name, value in (("PAUSE", .05), ("MAX_PAUSE", .05), ("FIRST_GAP", .004), ("MAX_GAP", .016)):
            p = mock.patch.object(pace, name, value)
            p.start()
            self.addCleanup(p.stop)

    def ask_all(self, site, n, host="c{}.wd5.myworkdayjobs.com"):
        """n companies, 4 at a time: how many were answered."""
        def one(i):
            try:
                http.get(f"https://{host.format(i)}/jobs")
                return True
            except RateLimited:
                return False
        with mock.patch.object(http.requests, "request", side_effect=site) as asked, ThreadPoolExecutor(4) as pool:
            return sum(pool.map(one, range(n))), asked.call_count

    def test_a_site_with_a_limit_is_read_in_full_by_slowing_down(self):
        seen = []

        def site(method, url, **kw):           # at most 12 requests in any 0.1 s
            now = time.monotonic()
            seen[:] = [t for t in seen if now - t < .1]
            if len(seen) >= 12:
                return Answer(429)
            seen.append(now)
            return Answer(200)
        self.assertEqual(self.ask_all(site, 150)[0], 150)

    def test_a_site_that_refuses_everything_is_left_alone_soon(self):
        answered, requests_made = self.ask_all(lambda *a, **kw: Answer(429), 170)
        self.assertEqual(answered, 0)
        self.assertLess(requests_made, 20)                     # it was 4 for every company: 680
        pace.second_chance()                                   # at the end of the check: asked again
        self.assertEqual(self.ask_all(lambda *a, **kw: Answer(200), 5)[0], 5)

    def test_other_sites_are_not_slowed_down(self):
        self.ask_all(lambda *a, **kw: Answer(429), 20)
        started = time.monotonic()
        self.assertEqual(self.ask_all(lambda *a, **kw: Answer(200), 100, host="c{}.greenhouse.io")[0], 100)
        self.assertLess(time.monotonic() - started, .5)

    def test_it_stops_after_a_while_and_speeds_up_again(self):
        p = pace.of("https://a.wd1.myworkdayjobs.com/x")
        p.refused(time.monotonic(), 0)
        with mock.patch.object(pace, "SPEED_UP_AFTER", 2):
            p.answered()
            p.answered()
        self.assertEqual((p.gap, p.stop_at), (0.0, None))
        p.refused(time.monotonic(), 0)
        p.stop_at = time.monotonic() - 1
        self.assertFalse(p.turn())


if __name__ == "__main__":
    unittest.main()
