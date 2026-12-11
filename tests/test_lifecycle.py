"""Tests for jobalert/core/lifecycle.  Run:  python3 -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.core import lifecycle  # noqa: E402
from jobalert.domain import Job, ScoredJob  # noqa: E402

T1, T2, T3 = "2026-11-01T10:00:00Z", "2026-11-02T10:00:00Z", "2026-11-03T10:00:00Z"


def job(i, title="Product Designer", req="", locs=("Austin, TX",)):
    return Job("Acme", str(i), title, f"https://acme.example/{i}", locs, "", "", req)


class ReconcileTest(unittest.TestCase):
    def test_first_fetch_all_new_second_nothing_new(self):
        r1 = lifecycle.reconcile({}, [job(1), job(2)], T1)
        self.assertTrue(r1.first_fetch)
        self.assertEqual(sorted(r1.new), ["1", "2"])
        r2 = lifecycle.reconcile(r1.records, [job(1), job(2)], T2)
        self.assertFalse(r2.first_fetch)
        self.assertEqual((r2.new, r2.closed, r2.reopened), ([], [], []))
        self.assertEqual(r2.records["1"]["first_seen"], T1)
        self.assertEqual(r2.records["1"]["last_seen"], T2)

    def test_one_miss_is_not_closed_two_are_and_return_reopens(self):
        r1 = lifecycle.reconcile({}, [job(1), job(2)], T1)
        r2 = lifecycle.reconcile(r1.records, [job(2)], T2)
        self.assertEqual(r2.closed, [])                                   # missed once
        self.assertNotIn("missing_since", lifecycle.reconcile(r2.records, [job(1), job(2)], T3).records["1"])
        r3 = lifecycle.reconcile(r2.records, [job(2)], T3)
        self.assertEqual((r3.closed, r3.records["1"]["closed"]), (["1"], T3))
        r4 = lifecycle.reconcile(r3.records, [job(1), job(2)], "2026-11-04T10:00:00Z")
        self.assertEqual((r4.new, r4.reopened), ([], ["1"]))
        self.assertNotIn("closed", r4.records["1"])
        self.assertEqual(r4.records["1"]["first_seen"], T1)

    def test_empty_title_keeps_stored_one(self):
        r1 = lifecycle.reconcile({}, [job(1)], T1)
        r2 = lifecycle.reconcile(r1.records, [Job("Acme", "1", "", "")], T2)
        self.assertEqual(r2.records["1"]["title"], "Product Designer")
        self.assertEqual(r2.records["1"]["url"], "https://acme.example/1")
        self.assertEqual(r2.closed, [])

    def test_input_not_modified(self):
        stored = {"1": {"first_seen": T1}}
        lifecycle.reconcile(stored, [], T2)
        self.assertEqual(stored, {"1": {"first_seen": T1}})


class RepostTest(unittest.TestCase):
    def test_same_title_new_id_is_a_hint(self):
        earlier = {"9": {"title": "Product Designer", "first_seen": T1}}
        self.assertIn("first seen on 2026-11-01", lifecycle.repost_hint(job(1), earlier, lambda jid: None))
        self.assertIn("marked Applied on 2026-11-02",
                      lifecycle.repost_hint(job(1), earlier, lambda jid: ("Applied", T2)))
        self.assertEqual(lifecycle.repost_hint(job(1, "UX Designer"), earlier, lambda jid: None), "")


class MergeTest(unittest.TestCase):
    def test_same_requisition_merged_with_locations(self):
        a = ScoredJob(job(1, req="R1", locs=("Austin, TX",)), 9, False)
        b = ScoredJob(job(2, req="R1", locs=("Remote - US",)), 7, False)
        c = ScoredJob(job(3, req="", locs=("NYC",)), 5, False)
        d = ScoredJob(job(4, req="", locs=("NYC",)), 4, False)        # no requisition id: never merged
        out = lifecycle.merge_by_requisition([a, b, c, d])
        self.assertEqual([s.job.job_id for s in out], ["1", "3", "4"])
        self.assertEqual(a.extra_locations, ["Remote - US"])
        self.assertEqual(a.merged_ids, ["2"])


if __name__ == "__main__":
    unittest.main()
