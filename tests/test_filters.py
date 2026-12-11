"""Tests for jobalert/core/filtering.  Run:  python3 -m unittest discover -s tests -v"""
import dataclasses
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.core import filtering as F  # noqa: E402
from jobalert.core.filtering.rules import experience, location, sponsorship, title  # noqa: E402
from jobalert.domain import Job  # noqa: E402

S = F.FilterConfig(titles=("ux designer", "product designer", "ux/ui designer", "interaction designer",
                           "experience designer"),
                   title_exclude=("intern", "graphic", "visual", "brand", "motion"))


def with_location(**changes):
    return dataclasses.replace(S, location=dataclasses.replace(S.location, **changes))


def job(title="Product Designer", locs=("New York, NY",), desc=""):
    return Job("Acme", "1", title, "u", list(locs), "", desc)


class TitleTest(unittest.TestCase):
    def test_includes(self):
        for t in ("Senior Product Designer", "Product Designer II", "UX/UI Designer", "UX / UI Designer",
                  "Sr. UX Designer, Payments", "Interaction Designer (Contract)", "Lead Product Designer"):
            self.assertTrue(title.title_match(t, S)[0], t)

    def test_not_a_title(self):
        for t in ("Product Manager", "Software Engineer", "Designer", "UX Researcher", "Product Creative Designer"):
            self.assertIsNone(title.title_match(t, S)[0], t)

    def test_excluded_words(self):
        for t in ("Product Designer Intern", "Product Designer, Internship", "Visual / Product Designer",
                  "Brand Product Designer"):
            d = F.check(job(t), S)
            self.assertFalse(d.keep, t)


class ExperienceTest(unittest.TestCase):
    def test_parse(self):
        cases = {
            "5+ years of experience in product design": (5, None),
            "3-5 years of experience": (3, 5),
            "3 to 6 years of relevant experience": (3, 6),
            "At least 4 years of UX experience": (4, None),
            "minimum of eight years experience": (8, None),
            "Five (5) years of experience designing products": (5, None),
            "5+ years of product design experience and 2+ years of experience leading teams": (5, None),
            "We value curiosity.": None,
            "Founded 20 years ago": None,
        }
        for text, want in cases.items():
            self.assertEqual(experience.years_required(text), want, text)

    def test_years_decide_over_title(self):
        # stated years override seniority words (Q4.1)
        self.assertTrue(F.check(job("Staff Product Designer", desc="4-6 years of experience"), S).keep)
        self.assertFalse(F.check(job("Product Designer", desc="10+ years of experience"), S).keep)
        self.assertTrue(F.check(job("Product Designer", desc="7+ years of experience"), S).keep)
        self.assertFalse(F.check(job("Product Designer", desc="1-2 years of experience"), S).keep)

    def test_no_years_title_decides(self):
        self.assertFalse(F.check(job("Staff Product Designer"), S).keep)
        self.assertFalse(F.check(job("Principal UX Designer"), S).keep)
        d = F.check(job("Lead Product Designer"), S)
        self.assertTrue(d.keep and d.rank_lower)
        self.assertTrue(F.check(job("Senior Product Designer"), S).keep)
        self.assertFalse(F.check(job("Product Designer, New Grad"), S).keep)
        self.assertFalse(F.check(job("Entry-Level Product Designer"), S).keep)


class LocationTest(unittest.TestCase):
    def test_place_of(self):
        self.assertEqual(location.place_of("San Francisco, CA").state, "CA")
        self.assertEqual(location.place_of("San Francisco").country, "US")
        self.assertEqual(location.place_of("Remote - US").country, "US")
        self.assertEqual(location.place_of("Remote - US").arrangement, "remote")
        self.assertEqual(location.place_of("Hybrid - Seattle, Washington").arrangement, "hybrid")
        self.assertEqual(location.place_of("London, United Kingdom").country, "other")
        self.assertEqual(location.place_of("Toronto, ON, CA").country, "other")
        self.assertEqual(location.place_of("Bengaluru").country, "other")
        self.assertIsNone(location.place_of("Remote").country)
        self.assertEqual(location.place_of("USA-TX-Austin").country, "US")
        self.assertEqual(location.place_of("US Remote").country, "US")
        self.assertEqual(location.place_of("Campinas, SP, br").country, "other")
        self.assertEqual(location.place_of("Austin, TX, us").country, "US")
        for us in ("San Francisco Office", "New York City (Hybrid)", "San Francisco Bay Area", "Remote, Nationwide",
                   "Boston MA", "Burlington Massachusetts", "CINCINNATI OHIO"):
            self.assertEqual(location.place_of(us).country, "US", us)
        for other in ("Warszawa", "Xiamen China", "Mohali, IND", "Abu Dhabi", "Vancouver Office"):
            self.assertEqual(location.place_of(other).country, "other", other)
        self.assertEqual(location.place_of("US / Canada").country, "US")

    def test_us_only(self):
        self.assertTrue(F.check(job(locs=["Austin, TX"]), S).keep)
        self.assertTrue(F.check(job(locs=["London, UK", "New York, NY"]), S).keep)   # any location counts
        self.assertFalse(F.check(job(locs=["London, UK"]), S).keep)
        self.assertTrue(F.check(job(locs=["Remote"]), S).keep)                        # Q5.1 default: keep
        self.assertTrue(F.check(job(locs=["Amsterdam, Netherlands; Austin, TX"]), S).keep)  # several in one string
        self.assertFalse(F.check(job(locs=["Amsterdam, Netherlands; London, United Kingdom"]), S).keep)

    def test_unknown_can_be_dropped(self):
        self.assertFalse(F.check(job(locs=["Remote"]), with_location(unknown="drop")).keep)
        self.assertFalse(F.check(job(locs=["London, UK"]), S).keep)                   # a known non-US place still drops

    def test_states_and_arrangements(self):
        s = with_location(states=("NY",))
        self.assertTrue(F.check(job(locs=["Brooklyn, NY"]), s).keep)
        self.assertFalse(F.check(job(locs=["Austin, TX"]), s).keep)
        self.assertTrue(F.check(job(locs=["Remote, United States"]), s).keep)      # remote anywhere in US
        s = with_location(states=("NY",), arrangements=("onsite", "hybrid"))
        self.assertFalse(F.check(job(locs=["Remote, United States"]), s).keep)

    def test_location_in_title_when_no_locations(self):
        self.assertTrue(F.check(job("Product Designer (Remote, US)", locs=[]), S).keep)


class SponsorshipTest(unittest.TestCase):
    def test_wording(self):
        no = ["We are unable to sponsor visas for this role.", "This role does not offer visa sponsorship.",
              "Candidates must be authorized to work in the US without the need for current or future sponsorship.",
              "No H1B sponsorship.", "Sponsorship is not available for this position."]
        yes = ["We sponsor visas.", "Visa sponsorship available.", "We are able to sponsor H-1B transfers."]
        for t in no:
            self.assertTrue(sponsorship.flags(t)["no_sponsor"], t)
        for t in yes:
            self.assertFalse(sponsorship.flags(t)["no_sponsor"], t)
        for t in ("Must be a U.S. citizen.", "Active Secret clearance required.", "This role is subject to ITAR."):
            self.assertTrue(sponsorship.flags(t)["citizens_only"], t)
        self.assertFalse(sponsorship.flags("Open to all candidates; we value citizens of the world.")["citizens_only"])

    def test_settings_drop_or_tag(self):
        j = job(desc="3+ years of experience. We cannot sponsor visas.")
        self.assertFalse(F.check(j, S).keep)
        s = dataclasses.replace(S, sponsorship=F.SponsorshipConfig(hide_no_sponsor=False))
        d = F.check(j, s)
        self.assertTrue(d.keep)
        self.assertIn("Says it can't sponsor", d.tags)

    def test_reasons_explain_keep(self):
        d = F.check(job("Senior Product Designer", ["Remote - US"], "4+ years of experience"), S)
        self.assertTrue(d.keep)
        self.assertTrue(any("title matches" in r for r in d.reasons))
        self.assertTrue(any("4+ years" in r for r in d.reasons))


class ListInterfaceTest(unittest.TestCase):
    def test_apply_returns_one_result_per_job_in_order(self):
        jobs = [job("Senior Product Designer"), job("Software Engineer"), job("UX Designer", ["London, UK"])]
        results = F.apply(jobs, S)
        self.assertEqual([r.job for r in results], jobs)
        self.assertEqual([r.keep for r in results], [True, False, False])
        self.assertTrue(all(r.reasons for r in results))

    def test_config_is_immutable(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            S.titles = ()


if __name__ == "__main__":
    unittest.main()
