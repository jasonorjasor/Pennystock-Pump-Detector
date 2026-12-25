"""The Reddit backtest: each account counted once, in the right session, using nothing from later."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))

from pennystock.lab import archive


class Archive(unittest.TestCase):
    def setUp(self):
        self.grid = pd.bdate_range("2023-01-02", periods=60)
        day = self.grid.tz_localize("UTC")
        self.hours = pd.DataFrame({"market_open": day + pd.Timedelta(hours=14), "market_close": day + pd.Timedelta(hours=21)}, index=self.grid)

    def said(self, *rows):
        return pd.DataFrame([(who, self.grid[day].tz_localize("UTC") + pd.Timedelta(hours=hour), "ABCD") for who, day, hour in rows], columns=["author", "when", "ticker"])

    def test_talk_after_the_close_belongs_to_the_next_session(self):
        counts = archive.per_session(self.said(("a", 3, 15), ("a", 3, 16), ("b", 3, 20), ("c", 3, 22)), self.hours, ["ABCD", "WXYZ"])
        self.assertEqual(counts.ABCD.iloc[2:6].tolist(), [0, 2, 1, 0])
        self.assertEqual(counts.WXYZ.sum(), 0)

    def test_a_loud_day_needs_three_accounts_and_a_quiet_past(self):
        counts = pd.DataFrame({"ABCD": np.zeros(60), "WXYZ": np.full(60, 9.0)}, index=self.grid)
        counts.loc[self.grid[[10, 30]], "ABCD"] = 6
        counts.loc[self.grid[50], "ABCD"] = 2
        loud = archive.loud_days(counts)
        self.assertEqual(loud.index[loud.ABCD].tolist(), [self.grid[30]])  # Day 10 has too little history.
        self.assertFalse(loud.WXYZ.any())

    def test_ordinary_words_and_busy_accounts_are_left_out(self):
        rows = [(f"u{i}", "HOUR", "bare") for i in range(60)] + [(f"u{i}", "ABCD", "cashtag" if i < 5 else "bare") for i in range(60)]
        rows += [("robot", f"T{i}", "cashtag") for i in range(51)] + [("robot", "ABCD", "cashtag")]
        table = pd.DataFrame(rows, columns=["author_hash", "ticker", "unit_type"]).assign(time=int(pd.Timestamp("2023-02-01", tz="UTC").timestamp()))
        with tempfile.TemporaryDirectory() as folder:
            table.to_parquet(Path(folder) / "m.parquet")
            kept, words = archive.read_mentions(Path(folder) / "m.parquet", ["ABCD", "HOUR"])
        self.assertEqual((words, len(kept), set(kept.ticker)), (["HOUR"], 60, {"ABCD"}))

    def test_posts_are_placed_before_and_after_the_jump(self):
        mentions = self.said(("a", 39, 15), ("b", 39, 23), ("c", 40, 12), ("d", 40, 16), ("e", 40, 22), ("f", 41, 3), ("g", 41, 15))
        jumps = pd.DataFrame({"ticker": ["ABCD", "WXYZ"], "session": [self.grid[40]] * 2})
        got = archive.timeline(jumps, archive.per_session(mentions, self.hours, ["ABCD", "WXYZ"]), mentions, self.hours)
        self.assertEqual({k: 2 * v for k, v in got["accounts"].items()}, dict(zip(archive.STRETCHES, [1, 1, 1, 1, 2, 1])))
        self.assertEqual(got["never_named"], .5)


if __name__ == "__main__":
    unittest.main()
