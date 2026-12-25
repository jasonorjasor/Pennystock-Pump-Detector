"""When people posted against when the price jumped: each post lands in the right stretch of time."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))

from pennystock.lab import talk


class Talk(unittest.TestCase):
    def setUp(self):
        self.days = pd.bdate_range("2026-03-02", periods=40)
        day = self.days.tz_localize("UTC")
        self.hours = pd.DataFrame({"market_open": day + pd.Timedelta(hours=14), "market_close": day + pd.Timedelta(hours=21)}, index=self.days)
        self.panel = pd.DataFrame({"session": self.days, "ticker": "ABCD", "return": 0.0})
        self.attention = pd.DataFrame({"session": self.days, "ticker": "ABCD", "authors": 0.0})

    def test_only_the_first_jump_in_twenty_sessions_counts(self):
        self.panel.loc[[5, 12, 39], "return"] = .3
        self.assertEqual(talk.jumps(self.panel, ["ABCD"]).session.tolist(), [self.days[5], self.days[39]])

    def test_posts_land_in_their_stretch_and_accounts_count_once(self):
        event = pd.DataFrame({"ticker": ["ABCD"], "session": [self.days[16]]})  # A Tuesday.
        at = self.days[16].tz_localize("UTC")
        times = {"a": -4, "f": 3, "b": 13, "c": 21, "d": 22, "e": 22.5}  # Hours from the jump day's midnight; open 14, close 21.
        posts = pd.DataFrame([("ABCD", who, at + pd.Timedelta(hours=h)) for who, h in times.items()] + [("ABCD", "d", at + pd.Timedelta(hours=23)), ("WXYZ", "z", at)],
                             columns=["ticker", "author", "posted_at"])
        got = talk.around(event, posts, self.attention, self.hours).iloc[0]
        self.assertEqual([got[k] for k in talk.STRETCHES], [1, 1, 1, 1, 2, 0])
        self.assertEqual(talk.summarize(talk.around(event, posts, self.attention, self.hours), 50)["after_minus_before"]["gap"], 0)

    def test_a_jump_with_uncollected_days_is_left_out(self):
        event = pd.DataFrame({"ticker": ["ABCD", "ABCD"], "session": [self.days[15], self.days[39]]})
        self.attention.loc[16, "authors"] = float("nan")
        self.assertTrue(talk.around(event, pd.DataFrame(columns=["ticker", "author", "posted_at"]), self.attention, self.hours).empty)


if __name__ == "__main__":
    unittest.main()
