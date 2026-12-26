import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock.lab import higher


class HigherTest(unittest.TestCase):
    def setUp(self):
        self.index = pd.bdate_range("2026-01-05", periods=30)

    def test_losing_half_counts_only_the_ten_sessions_after(self):
        price = np.full(30, 10.0)
        price[15:] = 5.0
        close = pd.DataFrame({"A": price, "B": np.r_[np.full(15, 10.0), np.full(15, 5.1)]}, index=self.index)
        days = pd.DataFrame({"session": self.index[[4, 5, 14, 15, 14]], "series": ["A", "A", "A", "A", "B"]})
        self.assertEqual(higher.halved(days, close).tolist(), [False, True, True, False, False])

    def test_rise_starts_at_the_first_price_a_stock_ever_had(self):
        close = pd.DataFrame({"IPO": [np.nan] * 10 + [4.0] * 10 + [6.0] * 10}, index=self.index)
        days = pd.DataFrame({"session": self.index[[15, 25]], "series": "IPO", "close": [4.0, 6.0]})
        self.assertEqual(higher.rise(days, close).tolist(), [1.0, 1.5])

    def test_the_ten_stocks_are_found_under_every_name_they_have(self):
        self.assertEqual(higher.named(pd.Series(["ORKT", "NUTR.gone", "UFG~1", "ORKTX", "AAPL"])).tolist(), [True, True, True, False, False])

    def test_a_group_of_estimates_that_falls_less_than_the_one_below_fails(self):
        def days(rates):
            return pd.concat([pd.DataFrame({"boosted": level, "ticker": [f"T{i}" for i in range(100)], "reversal": np.arange(100) < 100 * rate})
                              for level, rate in zip((.05, .15, .25), rates)], ignore_index=True)
        self.assertTrue(higher.groups(days((.05, .15, .3)))[1])
        self.assertFalse(higher.groups(days((.05, .3, .15)))[1])

    def test_a_price_sign_must_warn_in_every_half_year(self):
        rng, rows = np.random.default_rng(0), []
        for start, worse in (("2025-01-06", .6), ("2025-07-07", .1)):
            for flagged, rate in ((False, .1), (True, worse)):
                n = 2000
                rows.append(pd.DataFrame({"session": pd.Timestamp(start), "ticker": [f"T{i % 50}" for i in range(n)], "reversal": rng.random(n) < rate,
                                          "return": .25 if flagged else 0, "return_5d": 0, "vol_ratio": 1, "prior_volatility": .03,
                                          "return_20d": 0, "recent_reverse_split": 0, "price": 10}))
        table = higher.steps_table(pd.concat(rows, ignore_index=True))["jump 0.2"]
        self.assertGreater(table["times"][0], 1.3)
        self.assertFalse(table["passed"])


if __name__ == "__main__":
    unittest.main()
