"""Tests for jobalert/core/scoring and the rescore use case.  Run:  python3 -m unittest discover -s tests -v"""
import dataclasses
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.storage import Store  # noqa: E402
from jobalert.app import rescore  # noqa: E402
from jobalert.core import scoring  # noqa: E402
from jobalert.core.scoring import Points, ScoringConfig  # noqa: E402
from jobalert.domain import FilteredJob, Job  # noqa: E402

C = ScoringConfig(fit_words=("B2B", "design systems", "payments", "SaaS", "user research"),
                  common_words=("wireframes", "user flows", "end to end"),
                  industries=("Finance & fintech", "Travel & hospitality", "Software & internet"))


def scored(title="Designer", desc="", industries=(), rank_lower=False, config=C):
    f = FilteredJob(Job("Acme", "1", title, "u", (), "", desc), rank_lower=rank_lower)
    return scoring.score_one(f, config, industries)


class ScoreOneTest(unittest.TestCase):
    def test_fit_and_common_words(self):
        s = scored("Product Designer", "You'll own design systems for our B2B SaaS. Wireframes and user flows.")
        self.assertEqual(sorted(s.fit_found), ["B2B", "SaaS", "design systems"])
        self.assertEqual(sorted(s.common_found), ["user flows", "wireframes"])
        self.assertEqual(s.score, 3 * 3 + 2 * 0.5)

    def test_each_word_counts_once(self):
        self.assertEqual(scored(desc="payments").score, scored(desc="payments " * 20).score)

    def test_whole_words_only(self):
        self.assertEqual(scored(desc="B2Bx SaaSy prepayments").fit_found, [])
        self.assertEqual(scored(desc="design\n  systems").fit_found, ["design systems"])

    def test_title_bonus(self):
        self.assertEqual(scored("Product Designer, Payments", "payments").score - scored("Product Designer", "payments").score, 2)

    def test_industry_ranking(self):
        top, mid, none = (scored(industries=(i,)).score for i in ("Finance & fintech", "Travel & hospitality", "Retail"))
        self.assertGreater(top, mid)
        self.assertGreater(mid, none)
        self.assertEqual(none, 0)
        self.assertEqual(scored(industries=("Software & internet", "Finance & fintech")).score, top)  # best tag counts

    def test_ranked_lower_and_low_score(self):
        s = scored("Lead Product Designer", "payments", rank_lower=True)
        self.assertEqual(s.score, 3 - 4)
        self.assertTrue(s.low)
        self.assertFalse(scored(desc="payments B2B").low)

    def test_points_are_config(self):
        self.assertEqual(scored(desc="payments", config=dataclasses.replace(C, points=Points(fit=10))).score, 10)

    def test_explain_is_plain(self):
        lines = scored("Product Designer", "B2B payments, wireframes", ("Finance & fintech",)).explain()
        self.assertIn("Fit words found: B2B, payments", lines)
        self.assertTrue(any(line.startswith("industry \"Finance & fintech\" (your #1)") for line in lines))
        self.assertTrue(lines[-1].startswith("Score: "))


class LabelTest(unittest.TestCase):
    def test_labels_from_score(self):
        self.assertEqual(scored(desc="B2B payments SaaS design systems").label, "Strong fit")     # 12
        self.assertEqual(scored(desc="B2B payments").label, "Good fit")                          # 6
        self.assertEqual(scored(desc="payments").label, "Fair fit")                              # 3
        self.assertEqual(scored(desc="wireframes").label, "Low score")                           # 0.5

    def test_cutoffs_are_config(self):
        from jobalert.core.scoring import Labels
        c = dataclasses.replace(C, labels=Labels(strong=4, good=3.5))
        self.assertEqual(scored(desc="payments B2B", config=c).label, "Strong fit")

    def test_reason_line_is_plain(self):
        s = scored("Product Designer", "B2B payments", ("Finance & fintech",))
        self.assertEqual(s.reason, "Matches B2B, payments · Finance & fintech (your #1 industry)")
        self.assertEqual(scored(desc="nothing here").reason, "None of your fit words")
        many = scored(desc="B2B payments SaaS design systems user research")
        self.assertTrue(many.reason.endswith("and 1 more"))

    def test_details_keep_number_and_breakdown(self):
        lines = scored("Product Designer", "B2B payments", ("Finance & fintech",)).explain()
        self.assertEqual(lines[-1], "Score: 10 (Strong fit)")
        self.assertIn("fit word \"B2B\": +3", lines)


class RankTest(unittest.TestCase):
    def test_rank_sorts_kept_jobs_and_skips_dropped(self):
        jobs = [FilteredJob(Job("A", "1", "Designer", "u", (), "", "payments")),
                FilteredJob(Job("B", "2", "Designer", "u", (), "", "payments B2B SaaS")),
                FilteredJob(Job("C", "3", "Designer", "u", (), "", "payments B2B"), keep=False)]
        ranked = scoring.rank(jobs, C, industries_of=lambda company: ("Finance & fintech",) if company == "A" else ())
        self.assertEqual([s.job.company for s in ranked], ["B", "A"])
        self.assertIs(ranked[0].filtered, jobs[1])


class RescoreTest(unittest.TestCase):
    def test_rescore_window_and_progress(self):
        with tempfile.TemporaryDirectory() as d:
            st = Store(d)
            st.settings.save(st.settings.get().changed("scoring", fit_words=["B2B", "payments"]))
            st.jobs.save("Acme", {"1": {"first_seen": "2026-11-20T00:00:00Z", "title": "Product Designer",
                                        "matched": True},                                # inside the window
                                  "2": {"first_seen": "2026-10-01T00:00:00Z", "title": "Product Designer",
                                        "matched": True}})                               # first seen long ago
            for jid in ("1", "2"):
                st.descriptions.save("Acme", jid, "B2B payments")
            calls = []
            n = rescore(st, progress=lambda a, b: calls.append((a, b)), now="2026-11-23T00:00:00Z")
            recs = st.jobs.of_company("Acme")
            self.assertEqual(n, 1)
            self.assertEqual(recs["1"]["score"], 6)
            self.assertNotIn("score", recs["2"])
            self.assertEqual(calls, [(1, 1)])
            st.settings.save(st.settings.get().changed("scoring", fit_words=["payments"]))
            rescore(st, now="2026-11-23T00:00:00Z")
            self.assertEqual(st.jobs.of_company("Acme")["1"]["score"], 3)


if __name__ == "__main__":
    unittest.main()
