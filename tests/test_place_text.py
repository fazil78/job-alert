"""How places are shown: city, state and country in lists, each place once (core/place_text.py)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.core.place_text import readable_places  # noqa: E402


class PlaceTextTest(unittest.TestCase):
    def test_eightfold_codes_spelled_out_and_repeats_dropped(self):
        self.assertEqual(readable_places(["TX,US", "TX,US", "CO,US", "MA,US"]),
                         ["Texas, US", "Colorado, US", "Massachusetts, US"])

    def test_lists_show_state_and_country(self):
        self.assertEqual(readable_places(["1000 Nicollet Mall, Minneapolis, MN 55403-2542, United States of America",
                                          "Atlanta, GA, US", "Atlanta,GA,US", "", "Bangalore, India",
                                          "New York, One Manhattan West, Corp, United States of America",
                                          "USA - California - San Jose", "San Francisco Office", "Remote - USA",
                                          "Albany, 69 State St, Corp"]),
                         ["Minneapolis, MN, US", "Atlanta, GA, US", "Bangalore, India", "New York, NY, US",
                          "San Jose, CA, US", "San Francisco, CA, US", "Remote, US", "Albany"])

    def test_several_in_one_and_capitals(self):
        self.assertEqual(readable_places(["Bellevue, Washington; CINCINNATI, OHIO, United States of America"]),
                         ["Bellevue, WA, US", "Cincinnati, OH, US"])

    def test_whole_place_for_the_job_page_and_csv(self):
        self.assertEqual(readable_places(["Atlanta,GA,US", "TX,US"], whole=True), ["Atlanta, GA, US", "Texas, US"])

    def test_unknown_codes_left_alone(self):
        self.assertEqual(readable_places(["ON,CA", "Remote"]), ["ON, CA", "Remote"])


if __name__ == "__main__":
    unittest.main()
