"""Putting delisted companies back: splits are found, old symbols are kept apart, and nobody is counted twice."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))

from pennystock.lab import events, gone


def bars(days, close, volume=1000.):
    return [{"t": f"{d.date()}T04:00:00Z", "o": c, "h": c, "l": c, "c": c, "v": volume + i} for i, (d, c) in enumerate(zip(days, close))]


def yahoo(days, close, ticker, volume=1000., split=0.):
    return pd.DataFrame({"ticker": ticker, "date": days, "Open": close, "High": close, "Low": close, "Close": close,
                         "Volume": volume + np.arange(len(days)), "Stock Splits": split})


class Gone(unittest.TestCase):
    def setUp(self):
        self.days = pd.bdate_range("2024-07-08", periods=40)

    def test_a_reverse_split_is_found_and_undone(self):
        raw = np.r_[np.full(20, .5), np.full(20, 10.)]  # One for twenty.
        found = gone.tidy(bars(self.days, raw), bars(self.days, np.full(40, 10.)), "X.gone", "2025-01-01")
        self.assertEqual(found["Stock Splits"].iloc[20], .05)
        self.assertEqual(found["Stock Splits"].ne(0).sum(), 1)
        self.assertEqual(gone.on_tape(found).tape.tolist(), raw.tolist())
        # The same price on the tape that the backtest itself works out.
        self.assertTrue(np.allclose(events.repair(found)[0].traded, raw))

    def test_small_rounding_is_not_a_split(self):
        self.assertEqual(gone.splits(pd.Series([.0512, .0498, .0503]), pd.Series([.05, .05, .05])).tolist(), [0, 0, 0])

    def test_days_after_the_removal_and_from_an_older_company_are_dropped(self):
        old, later = pd.bdate_range("2022-08-01", periods=5), pd.bdate_range("2025-06-02", periods=5)
        days = old.append(self.days).append(later)
        rows = bars(days, np.full(len(days), 2.))
        found = gone.tidy(rows, rows, "X.gone", self.days[-1])
        self.assertEqual((found.date.min(), found.date.max()), (self.days[0], self.days[-1]))
        self.assertTrue(gone.tidy([], [], "X.gone", self.days[-1]).empty)

    def test_a_stopped_stock_does_not_look_calm(self):
        rows = bars(self.days, np.full(40, 2.))
        for row in rows[25:]:
            row["v"] = 0
        self.assertEqual(len(gone.tidy(rows, rows, "X.gone", "2025-01-01")), 25)

    def test_a_renamed_company_is_not_counted_twice(self):
        price, other = (np.exp(np.random.default_rng(seed).normal(0, .06, 40).cumsum()) for seed in (1, 2))
        removed = pd.concat([yahoo(self.days, price, "OLD.gone"), yahoo(self.days, other, "DEAD.gone")])
        # The same company under a new symbol, with every price changed by a later split.
        found = gone.already_there(removed, yahoo(self.days, price * 20, "NEW")).set_index("ticker")
        self.assertEqual((found.twice.to_dict(), found.listed_as["OLD.gone"]), ({"OLD.gone": True, "DEAD.gone": False}, "NEW"))

    def test_the_old_data_is_only_read(self):
        with tempfile.TemporaryDirectory() as temp:
            old, full = Path(temp) / "old", Path(temp) / "full"
            for part in (old, old / "earlier", old / "filings"):
                part.mkdir()
                yahoo(self.days, np.full(40, 2.), "LIVE").to_parquet(part / "bars_000.parquet")
            (old / "filings" / "companies.json").write_text('{"LIVE": 1}')
            before = {p: p.read_bytes() for p in old.rglob("*") if p.is_file()}
            gone.combine(yahoo(self.days, np.full(40, 1.), "DEAD.gone"), {"DEAD.gone": 2}, old, full)
            self.assertEqual(before, {p: p.read_bytes() for p in old.rglob("*") if p.is_file()})
            self.assertEqual(set(gone.market.load(full).ticker), {"LIVE", "DEAD.gone"})
            with self.assertRaises(ValueError):
                gone.combine(yahoo(self.days, np.full(40, 1.), "DEAD.gone"), {}, old, old)

    def test_the_range_counts_only_unknown_days_of_removed_stocks(self):
        panel = pd.DataFrame({"ticker": ["A", "A", "B.gone", "B.gone", "C.gone"], "session": pd.to_datetime(["2025-01-02", "2025-01-03"] * 2 + ["2025-01-02"]),
                              "known": [True, False, True, False, False], "reversal": [False, False, True, False, False], "price": [2, 2, 1, .4, 4]})
        found = gone.last_days(panel)
        self.assertEqual((found["unknown_days"], found["under_a_dollar"], found["if_none_fell"], found["if_cheap_ones_fell"]), (2, 1, .25, .5))


if __name__ == "__main__":
    unittest.main()
