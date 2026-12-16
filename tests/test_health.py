"""Tests for jobalert/core/health.  Run:  python3 -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.core import health  # noqa: E402
from jobalert.core.health import FAILED, OK, SKIPPED, CompanyHealth  # noqa: E402


def day(n):
    return f"2026-11-{n:02d}T10:00:00Z"


class HealthTest(unittest.TestCase):
    def test_broken_after_three_failed_days_reset_by_success(self):
        h, events = CompanyHealth(), []
        for n in (1, 1, 2, 3):                       # two runs on day 1 count once
            h, e = health.apply_outcome(h, FAILED, day(n))
            events.append(e)
        self.assertTrue(h.broken)
        self.assertEqual(events, ["", "", "", "broke"])
        h, _ = health.apply_outcome(h, OK, day(4))
        self.assertFalse(h.broken)
        self.assertEqual(h.last_ok, day(4))

    def test_refused_for_three_days_is_unread_until_a_good_read(self):
        h = CompanyHealth(last_ok=day(1))
        for d in (1, 2, 3):
            h = health.note_refusal(health.note_refusal(h, day(d)), day(d))
        self.assertFalse(h.unread)                          # day 1 had a good read
        h = health.note_refusal(h, day(4))
        self.assertTrue(h.unread and not h.broken)
        self.assertEqual(health.apply_outcome(h, OK, day(5))[0].skipped_days, [])
        # another computer on an older version read it: that counts, whatever the list says
        self.assertFalse(CompanyHealth.from_dict({**h.to_dict(), "last_ok": day(4)}).unread)

    def test_skipped_changes_nothing(self):
        h = CompanyHealth(failed_days=["2026-11-01"])
        self.assertEqual(health.apply_outcome(h, SKIPPED, day(2))[0], h)

    def test_defunct_returns_automatically(self):
        h, event = health.apply_outcome(CompanyHealth(defunct=True), OK, day(5))
        self.assertFalse(h.defunct)
        self.assertEqual(event, "returned")

    def test_connection_failure(self):
        self.assertTrue(health.is_connection_failure({"a": FAILED, "b": FAILED, "c": OK}))
        self.assertFalse(health.is_connection_failure({"a": FAILED, "b": OK, "c": OK}))
        self.assertFalse(health.is_connection_failure({"a": SKIPPED}))

    def test_quiet_due(self):
        hs = {"quiet": CompanyHealth(last_ok=day(20), last_new=day(1)),
              "busy": CompanyHealth(last_ok=day(20), last_new=day(19)),
              "checked": CompanyHealth(last_ok=day(20), last_new=day(1), last_quiet_check=day(18)),
              "never_ok": CompanyHealth()}
        self.assertEqual(health.quiet_due(hs, day(20)), ["quiet"])

    def test_round_trip(self):
        h = CompanyHealth(failed_days=["2026-11-01"], defunct=True)
        self.assertEqual(CompanyHealth.from_dict(h.to_dict()), h)


if __name__ == "__main__":
    unittest.main()
