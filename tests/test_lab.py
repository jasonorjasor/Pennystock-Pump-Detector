"""The market lab: identical rules at scale, repaired splits, no future data, honest accounting."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock.calendar import sessions_between
from pennystock.core import OHLCV, calculate_pump_score, outcome_from_bars
from pennystock.lab import backtest, events, market, model, replicate

SESSIONS = sessions_between("2024-06-03", "2025-12-31")


def history(ticker, seed, n=140, jumpy=.06):
    """A random walk with a few volume surges, in provider layout."""
    rng = np.random.default_rng(seed)
    close = 2 * np.exp(np.cumsum(rng.normal(0, jumpy, n)))
    opened = close * np.exp(rng.normal(0, jumpy / 3, n))
    volume = rng.lognormal(13, .4, n)
    for at in rng.integers(25, n - 1, 4):
        volume[at] *= 15
    top, bottom = np.maximum(opened, close), np.minimum(opened, close)
    return pd.DataFrame({"ticker": ticker, "date": SESSIONS[:n], "Open": opened, "High": top * 1.05, "Low": bottom * .95,
                         "Close": close, "Volume": volume, "Stock Splits": 0.0})


class RuleParityTests(unittest.TestCase):
    def test_matrix_rules_equal_the_frozen_functions(self):
        frames = [history(f"T{k}", k) for k in range(6)]
        frames[2].loc[60, "Close"] = np.nan
        frames[3].loc[80, "Volume"] = 0
        frames[4] = frames[4].drop(index=70)
        long, _ = events.repair(pd.concat(frames, ignore_index=True))
        m = events.matrices(long)
        _, eligible, points = events.score(m)
        known, sharp, r10 = events.outcomes(m["Close"])
        grid, alerts, finals = m["Close"].index, 0, 0
        for ticker in m["Close"]:
            bars = pd.DataFrame({f: m[f][ticker] for f in OHLCV})
            frozen = calculate_pump_score(bars)
            self.assertEqual(frozen.pump_score.tolist(), points[ticker].where(eligible[ticker], 0).tolist())
            self.assertEqual(frozen.eligible.tolist(), eligible[ticker].tolist())
            alerts += int(frozen.flag.sum())
            for at in range(0, len(grid) - 11, 7):
                result = outcome_from_bars(bars, grid[at], grid[at:at + 11], grid[-1])
                self.assertEqual(result["state"] == "final", bool(known[ticker].iloc[at]))
                if result["state"] == "final":
                    finals += 1
                    self.assertEqual(result["outcome"] == "sharp_reversal", bool(sharp[ticker].iloc[at]))
                    self.assertAlmostEqual(result["return_10d"], r10[ticker].iloc[at])
        self.assertGreater(alerts, 5)
        self.assertGreater(finals, 50)

    def test_nothing_in_a_row_depends_on_later_bars(self):
        long = pd.concat([history(f"T{k}", k) for k in range(5)], ignore_index=True)
        cut = SESSIONS[100]
        full, _ = events.panel(long)
        early, _ = events.panel(long[long.date <= cut])
        a, b = (p[p.session == cut].set_index("ticker")[model.FEATURES].astype(float) for p in (full, early))
        self.assertGreater(len(a), 0)
        pd.testing.assert_frame_equal(a, b)
        self.assertFalse(early[early.session == cut].known.any())


class SplitRepairTests(unittest.TestCase):
    AT = 90

    def broken(self, recorded):
        """A 1-for-50 reverse split on day 90 that the provider never applied to earlier bars."""
        true = history("AAA", 3)
        bars = true.copy()
        for field in events.PRICES:
            bars.loc[self.AT:, field] *= 50
        bars.loc[self.AT:, "Volume"] /= 50
        if recorded:
            bars.loc[self.AT, "Stock Splits"] = .02
        return true, bars

    def test_a_recorded_split_is_applied_and_the_tape_price_kept(self):
        true, bars = self.broken(True)
        fixed, report = events.repair(bars)
        self.assertEqual(report, {"breaks": 1, "rescaled": 1, "cut": 0})
        np.testing.assert_allclose(fixed.Close.pct_change()[1:], true.Close.pct_change()[1:])
        np.testing.assert_allclose(fixed.traded, bars.Close)

    def test_an_unrecorded_split_cuts_the_history(self):
        _, bars = self.broken(False)
        fixed, report = events.repair(bars)
        self.assertEqual(report["cut"], 1)
        self.assertEqual(fixed.ticker.unique().tolist(), ["AAA~1", "AAA"])
        rows, _ = events.panel(bars)
        self.assertEqual(rows.ticker.unique().tolist(), ["AAA"])
        self.assertLess(rows.return_10d.max(), 5)

    def test_a_real_squeeze_with_volume_is_left_alone(self):
        bars = history("AAA", 3)
        for field in events.PRICES:
            bars.loc[self.AT:, field] *= 6
        bars.loc[self.AT, "Volume"] *= 400
        fixed, report = events.repair(bars)
        self.assertEqual(report["breaks"], 0)
        np.testing.assert_allclose(fixed.Close, bars.Close)

    def test_a_split_applied_to_the_wrong_side_is_cut(self):
        bars = history("AAA", 3)
        for field in events.PRICES:
            bars.loc[self.AT:, field] *= .01
        bars.loc[self.AT, "Stock Splits"] = .01
        self.assertEqual(events.repair(bars)[1]["cut"], 1)

    def test_price_limit_uses_the_tape_not_adjusted_history(self):
        bars = history("AAA", 3)
        for field in events.PRICES:
            bars[field] *= 20
        bars["Volume"] /= 20
        bars.loc[130, "Stock Splits"] = .05
        rows, _ = events.panel(bars)
        self.assertTrue((rows.session < SESSIONS[130]).all())
        self.assertGreater(len(rows), 50)


class BacktestTests(unittest.TestCase):
    def setUp(self):
        n = 40
        close = np.full(n, 2.0)
        close[11:] = 1.0
        opened = close.copy()
        opened[11] = 1.6
        self.m = {k: pd.DataFrame({"AAA": v}, index=SESSIONS[:n]) for k, v in (("Close", close), ("Open", opened))}

    def flags(self, *days):
        return pd.DataFrame({"session": SESSIONS[list(days)], "ticker": "AAA", "series": "AAA", "alert": True})

    def test_entry_is_the_next_open_not_the_alert_close(self):
        book = backtest.trades(self.flags(10), self.m)
        self.assertEqual(book.entry[0], 1.6)
        self.assertAlmostEqual(book[10][0], 1 / 1.6 - 1)
        self.assertAlmostEqual(backtest.net(book, "short", .01, 1.0)[0], .375 - .01 * 1.625 - 10 / 252)
        self.assertAlmostEqual(backtest.net(book, "buy", .01)[0], -.375 - .01 * 1.625)

    def test_one_position_per_ticker_and_no_unfinished_trades(self):
        self.assertEqual(len(backtest.trades(self.flags(10, 12, 20, 21, 35), self.m)), 2)

    def test_equity_matches_the_single_position(self):
        book = backtest.trades(self.flags(10), self.m)
        for side, borrow in (("buy", 0), ("short", 1.0)):
            curve = backtest.equity(book, SESSIONS[:40], side, .01, borrow)
            self.assertAlmostEqual(curve.iloc[-1], 1 + backtest.NAME_CAP * backtest.net(book, side, .01, borrow)[0])
            self.assertEqual(curve.iloc[10], 1)

    def test_a_stock_that_stops_trading_exits_at_its_last_price(self):
        self.m["Close"].iloc[14:] = np.nan
        self.assertAlmostEqual(backtest.trades(self.flags(10), self.m)[10][0], 1 / 1.6 - 1)


class ModelTests(unittest.TestCase):
    def frame(self, sessions=330, tickers=30, seed=5):
        rng = np.random.default_rng(seed)
        days = pd.MultiIndex.from_product([SESSIONS[:sessions], [f"T{k:02d}" for k in range(tickers)]], names=["session", "ticker"]).to_frame(index=False)
        for feature in model.FEATURES:
            days[feature] = rng.lognormal(0, 1, len(days))
        days["reversal"] = rng.random(len(days)) < .1 + .6 * (days.price_z > 2)
        days["alert"], days["known"], days["return_10d"] = days.score > 5, True, rng.normal(0, .1, len(days))
        return days

    def test_training_outcomes_finish_before_each_test_quarter(self):
        days = self.frame()
        found = list(model.splits(days.session, "2025-04-01"))
        # 2025Q2 is skipped: only 197 finished training sessions come before it.
        self.assertEqual([q for q, _, _ in found], ["2025Q3"])
        order = list(SESSIONS)
        for _, train, test in found:
            self.assertLess(order.index(days.session[train].max()) + events.HOLD, order.index(days.session[test].min()))

    def test_model_finds_a_planted_signal_the_score_does_not_have(self):
        result = model.evaluate(model.walk_forward(self.frame(), "2025-04-01"))
        by = {r["ranking"]: r for r in result["rankings"]}
        self.assertGreater(by["logistic"]["auc"], .6)
        self.assertGreater(by["boosted"]["auc"], .6)
        self.assertAlmostEqual(by["score"]["auc"], .5, delta=.05)
        self.assertEqual(by["score"]["overlap_with_alerts"], 1)
        self.assertEqual(len({r["picks"] for r in result["rankings"]}), 1)
        self.assertGreater(result["versus"]["boosted_minus_score"]["ci"][0], 0)

    def test_daily_auc_matches_scikit_learn(self):
        from sklearn.metrics import roc_auc_score
        days = self.frame(sessions=3)
        days["score"] = days.score.round()
        mine = model.daily_auc(days, "score")
        for session, part in days.groupby("session"):
            self.assertAlmostEqual(mine[session], roc_auc_score(part.reversal, part.score))


class ReplicationTests(unittest.TestCase):
    def test_volatility_alone_is_not_mistaken_for_an_alert_effect(self):
        rng = np.random.default_rng(2)
        n = 60_000
        days = pd.DataFrame({"session": rng.choice(SESSIONS[:120], n), "ticker": rng.integers(0, 300, n).astype(str), "known": True,
                             "prior_volatility": rng.random(n), "return_10d": rng.normal(0, .1, n), "score": 0})
        # Jumpy stocks reverse more and are flagged more; the alert itself adds nothing.
        days["alert"] = rng.random(n) < .3 * days.prior_volatility
        days["score"] = days.alert * 60
        days["reversal"] = rng.random(n) < .8 * days.prior_volatility
        result = replicate.replicate(days)
        self.assertGreater(result["alert_reversal"] - result["ordinary_reversal"], .1)
        self.assertLess(abs(result["matched_excess"]), .02)
        self.assertLess(result["matched_excess_ci"][0], result["matched_excess_ci"][1])


class BuildTests(unittest.TestCase):
    def test_build_writes_results_the_page_can_use(self):
        from pennystock.lab.commands import build
        from pennystock.tracker.site import market_results
        from pennystock.tracker.store import open_store
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            pd.concat([history(f"T{k:02d}", k, 330) for k in range(24)]).to_parquet(root / "bars_000.parquet")
            build(root)
            with open_store(root / "tracker.db") as store:
                shown = market_results(root, store)
                self.assertIsNone(market_results(root / "nothing", store))
        json.dumps(shown, allow_nan=False)
        self.assertEqual(set(shown["model"]["by_quarter"]), {"2025Q3"})
        self.assertGreater(shown["positions"][1], 0)
        self.assertIsNone(shown["halts"])


class DownloadTests(unittest.TestCase):
    def test_download_resumes_and_reports_failures(self):
        symbols, calls = [f"S{k:03d}" for k in range(250)], []
        def fetch(chunk, start, end):
            calls.append(chunk[0])
            if chunk[0] == "S100" and calls.count("S100") <= 3:
                raise OSError("rate limited")
            return pd.concat([history(s, 1, 40) for s in chunk])
        with tempfile.TemporaryDirectory() as root:
            first = market.download("2025-01-01", symbols, folder=root, fetch=fetch, sleep=lambda s: None)
            self.assertEqual((first["state"], [f["chunk"] for f in first["failed"]]), ("partial", [1]))
            second = market.download("2025-01-01", symbols, folder=root, fetch=fetch, sleep=lambda s: None)
            self.assertEqual((second["state"], calls.count("S000"), calls.count("S200")), ("complete", 1, 1))
            self.assertEqual(market.load(root).ticker.nunique(), 250)
            with self.assertRaisesRegex(ValueError, "different download"):
                market.download("2025-02-01", symbols, folder=root, fetch=fetch)


if __name__ == "__main__":
    unittest.main()
