"""The estimates for sudden days must come only from earlier days the page already rates."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock.lab import model, sudden


class Watcher:
    """Stands in for a model and remembers what it was shown."""
    seen = []

    def fit(self, x, y):
        Watcher.seen.append(set(x.index))
        return self

    def predict_proba(self, x):
        return np.column_stack([np.zeros(len(x)), np.full(len(x), .4)])


class SuddenTests(unittest.TestCase):
    def test_models_learn_only_from_earlier_rated_days(self):
        sessions, rng = pd.bdate_range("2024-07-01", "2025-12-31"), np.random.default_rng(1)
        days = pd.DataFrame({"session": np.repeat(sessions, 4), "ticker": np.tile(["AA", "BB", "CC", "DD"], len(sessions))})
        for name in model.FEATURES:
            days[name] = rng.random(len(days))
        days["rated"] = days.ticker.isin(["AA", "BB"])
        days = days.assign(sudden=~days.rated, alert=True, reversal=rng.random(len(days)) < .3, return_10d=0.0)
        Watcher.seen = []
        found = sudden.transfer(days, make=lambda: {"boosted": Watcher()})
        self.assertEqual(set(found.ticker), {"CC", "DD"})
        self.assertEqual(found.session.min(), pd.Timestamp("2025-07-01"))
        for used, start in zip(Watcher.seen, ("2025-07-01", "2025-10-01")):
            shown = days.loc[sorted(used)]
            self.assertTrue(shown.rated.all())
            # The last outcome finishes before the judged quarter starts.
            self.assertLess(shown.session.max() + pd.offsets.BDay(10), pd.Timestamp(start))

    def test_levels_must_rise_and_need_enough_stocks(self):
        def table(rates, stocks=40):
            return pd.concat([pd.DataFrame({"ticker": [f"T{i}" for i in range(stocks)] * 5, "boosted": at, "reversal": np.arange(stocks * 5) < rate * stocks * 5})
                              for at, rate in zip((.1, .25, .4, .6), rates)], ignore_index=True)
        self.assertTrue(sudden.levels(table((.1, .2, .4, .6)))[1])
        self.assertFalse(sudden.levels(table((.1, .4, .2, .6)))[1])
        self.assertFalse(sudden.levels(table((.1, .2, .4, .6), stocks=20))[1])


if __name__ == "__main__":
    unittest.main()
