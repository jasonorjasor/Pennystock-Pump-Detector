"""The big line and the pretend trades: every stock once, on real trading days, with the tested results."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pennystock import check, doubling
from pennystock.lab import events
from test_lab import SESSIONS

LAST = {"AAA": .5, "BBB": .8, "CCC": 1.5, "DDD": .4, "EEE": .9, "FFF": .7}


def stock(ticker, last, days=120, at=80):
    """Flat at $2, doubled on day `at`, then a steady move to `last` times that ten sessions later."""
    close = np.r_[np.full(at, 2.0), 4.2 * np.exp(np.minimum(np.arange(days - at) / 10, 1) * np.log(last))]
    close *= np.exp(np.random.default_rng(len(ticker) + ord(ticker[0])).normal(0, .001, days))
    close[at + 10] = close[at] * last
    return pd.DataFrame({"ticker": ticker, "date": SESSIONS[:days], "Open": close, "High": close * 1.01, "Low": close * .99, "Close": close,
                         "Volume": np.where(np.arange(days) == at, 5e6, 1e6) * (1 + .05 * np.sin(np.arange(days))), "Stock Splits": 0.0})


class DoublingTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)

    def build(self, bars):
        bars.to_parquet(self.root / "bars_000.parquet")
        panel = events.panel(bars)[0]
        days = panel[panel.known]
        shared = doubling.build(days, check._run_up(days), self.root, self.root / "trades.json")
        return shared, json.loads((self.root / "trades.json").read_text(encoding="utf-8")), days

    def test_each_stock_counts_once_and_ends_where_the_tested_result_does(self):
        shared, saved, days = self.build(pd.concat([stock(t, last) for t, last in LAST.items()], ignore_index=True))
        self.assertEqual({t["ticker"]: round(t["path"][-1], 2) for t in saved["trades"]}, LAST)
        self.assertEqual({t["session"] for t in saved["trades"]}, {str(SESSIONS[80].date())})
        self.assertGreater((check._run_up(days) >= 1).sum(), len(LAST))  # Several days qualify; the first is used.
        self.assertEqual({(len(t["path"]), t["path"][saved["before"]]) for t in saved["trades"]}, {(26, 1.0)})
        self.assertEqual((shared["stocks"], len(shared["path"]), shared["path"][shared["before"]]), (6, 51, 1.0))
        self.assertAlmostEqual(shared["path"][shared["before"] + shared["hold"]], .75, places=2)
        self.assertAlmostEqual(shared["lower"], 5 / 6, places=3)
        # Five of these six always include enough losers to lose money overall, whichever one is left out.
        self.assertEqual(shared["runs_lost"], 1)

    def test_days_above_five_dollars_are_part_of_the_line(self):
        bars = pd.concat([stock(t, last) for t, last in (LAST | {"AAA": 3}).items()], ignore_index=True)
        _, saved, days = self.build(bars)
        path = next(t["path"] for t in saved["trades"] if t["ticker"] == "AAA")
        self.assertLess(len(days[(days.ticker == "AAA") & (days.session > SESSIONS[80]) & (days.session <= SESSIONS[90])]), 5)
        self.assertAlmostEqual(path[-1], 3, places=3)
        self.assertEqual(path[16:], sorted(path[16:]))

    def test_a_short_history_leaves_the_early_days_empty(self):
        bars = pd.concat([stock(t, last) for t, last in LAST.items()] + [stock("GGG", .6).iloc[56:]], ignore_index=True)
        shared, saved, _ = self.build(bars)
        path = next(t["path"] for t in saved["trades"] if t["ticker"] == "GGG")
        self.assertNotIn(None, path)
        self.assertEqual((shared["stocks"], shared["fewest"]), (7, 6))

    def test_prices_that_disagree_with_the_tested_results_are_refused(self):
        bars = pd.concat([stock(t, last) for t, last in LAST.items()], ignore_index=True)
        _, _, days = self.build(bars)
        with self.assertRaisesRegex(ValueError, "do not match"):
            doubling.build(days.assign(return_10d=days.return_10d + .01), check._run_up(days), self.root, self.root / "trades.json")

    def test_the_stored_line_is_complete(self):
        kept = check.reference()["doubling"]
        self.assertEqual(kept["stocks"], check.reference()["signs"]["run_up"][-1]["stocks"])
        self.assertEqual((len(kept["path"]), kept["path"][kept["before"]]), (kept["before"] + doubling.AFTER + 1, 1.0))
        self.assertGreater(kept["fewest"], .9 * kept["stocks"])


if __name__ == "__main__":
    unittest.main()
