"""Missed-session recovery: complete, separate from the prospective record, and harmless to it."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock import pipeline
from pennystock.calendar import logged_late, sessions_between
from pennystock.catchup import approved_at, catch_up, find_gaps
from pennystock.cli import daily
from pennystock.discovery import read_registry
from pennystock.storage import read_csv, save_json
from pennystock.study import study_report

SESSIONS = sessions_between("2026-05-01", "2026-10-30")
START = 60


def frame(spike=None):
    close, volume = np.full(len(SESSIONS), 2.0), np.full(len(SESSIONS), 100000.0)
    close += np.arange(len(SESSIONS)) % 2 * .01
    volume += np.arange(len(SESSIONS)) % 3 * 100
    if spike is not None:
        close[spike:] = 3.0
        volume[spike] = 5e6
    return pd.DataFrame({"Date": SESSIONS, "Open": close, "High": close * 1.02, "Low": close * .98,
                         "Close": close, "Volume": volume})


def day(offset):
    return str(SESSIONS[START + offset].date())


class CatchUpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace, self.prices = self.root / "study", self.root / "prices"
        self.prices.mkdir()
        self.watch = self.root / "watch.txt"
        self.watch.write_text("AAA\nBBB\n")
        frame(spike=START + 2).to_csv(self.prices / "AAA.csv", index=False)
        frame().to_csv(self.prices / "BBB.csv", index=False)
        self.run_day(0)
        # The registry was created just now; date it before the study so replay can see it.
        registry = read_registry(self.workspace)
        for row in registry["transitions"]:
            row["timestamp"] = "2026-06-01T00:00:00+00:00"
        save_json(self.workspace / "candidates.json", registry)

    def run_day(self, offset):
        with contextlib.redirect_stdout(io.StringIO()):
            return daily(self.workspace, day(offset), self.prices, self.watch)

    def rows(self):
        return read_csv(self.workspace / "observations.csv").set_index(["session", "ticker"])

    def test_skipped_sessions_are_recovered_with_their_alerts(self):
        result = self.run_day(4)
        self.assertEqual(result["catch_up"]["sessions"], [day(1), day(2), day(3)])
        self.assertEqual(result["catch_up"]["alerts"], 1)
        rows = self.rows()
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows.scan_status[day(2), "AAA"], "alert")
        self.assertEqual(rows.scan_status[day(1), "AAA"], "no_signal")
        # The dashboard's "latest scan" must stay today's, not a recovered session.
        self.assertEqual(json.loads((self.workspace / "latest_scan.json").read_text())["session"], day(4))
        snapshots = read_registry(self.workspace)["universe_snapshots"]
        self.assertEqual([s["session"] for s in snapshots if s.get("reconstructed")], [day(1), day(2), day(3)])

    def test_recovery_scores_exactly_what_an_on_time_scan_would_have(self):
        self.run_day(4)
        recovered = self.rows().loc[day(2)]
        other = self.root / "on_time"
        with contextlib.redirect_stdout(io.StringIO()):
            pipeline.scan(other, day(2), watchlist=self.watch, mode="override", prices_dir=self.prices)
        on_time = read_csv(other / "observations.csv").set_index("ticker")
        for column in ("scan_status", "pump_score", "alert_price", "vol_z", "daily_return", "explanation"):
            self.assertEqual(recovered[column].to_dict(), on_time[column].to_dict(), column)

    def test_good_rows_are_never_replaced_and_failures_are_retried(self):
        broken = frame()
        broken.loc[START + 1, "Close"] = np.nan
        broken.to_csv(self.prices / "BBB.csv", index=False)
        self.run_day(1)
        self.assertEqual(self.rows().scan_status[day(1), "BBB"], "invalid")
        kept = self.rows().loc[(day(1), "AAA")]
        frame().to_csv(self.prices / "BBB.csv", index=False)
        frame(spike=START + 1).to_csv(self.prices / "AAA.csv", index=False)
        result = self.run_day(2)["catch_up"]
        self.assertEqual((result["recovered"], result["still_missing"]), (1, 0))
        self.assertEqual(self.rows().scan_status[day(1), "BBB"], "no_signal")
        pd.testing.assert_series_equal(self.rows().loc[(day(1), "AAA")], kept)

    def test_a_dead_ticker_does_not_add_rows_every_day(self):
        frame().iloc[:START + 1].to_csv(self.prices / "BBB.csv", index=False)
        self.run_day(2)
        count, attempts = len(self.rows()), len(list((self.workspace / "attempts").glob("*_catchup_*")))
        self.assertEqual(self.rows().scan_status[day(1), "BBB"], "stale")
        result = catch_up(self.workspace, day(2), self.prices)
        self.assertEqual((result["recovered"], result["still_missing"]), (0, 1))
        self.assertEqual((len(self.rows()), len(list((self.workspace / "attempts").glob("*_catchup_*")))), (count, attempts))

    def test_a_broken_catch_up_cannot_cost_todays_scan(self):
        with patch("pennystock.catchup.find_gaps", side_effect=RuntimeError("boom")):
            result = self.run_day(1)
        self.assertEqual((result["state"], result["catch_up"]["state"]), ("complete", "failed"))
        self.assertIn((day(1), "AAA"), self.rows().index)

    def test_universe_is_rebuilt_as_it_stood_at_the_close(self):
        log = [{"ticker": "AAA", "new_state": "approved", "timestamp": "2026-07-01T00:00:00+00:00"},
               {"ticker": "BBB", "new_state": "approved", "timestamp": "2026-07-10T20:30:00+00:00"},
               {"ticker": "AAA", "new_state": "held", "timestamp": "2026-07-20T00:00:00+00:00"}]
        self.assertEqual(approved_at(log, "2026-07-10T20:00:00Z"), ["AAA"])
        self.assertEqual(approved_at(log, "2026-07-13T20:00:00Z"), ["AAA", "BBB"])
        self.assertEqual(approved_at(log, "2026-07-21T20:00:00Z"), ["BBB"])

    def test_the_current_session_is_left_for_the_next_run(self):
        self.assertEqual(find_gaps(self.workspace, day(0))[0], {})

    def test_progress_counts_on_time_scans_and_separates_recovered_alerts(self):
        self.run_day(4)
        path = self.workspace / "observations.csv"
        rows = read_csv(path)
        closes = {day(n): f"{day(n)}T21:00:00+00:00" for n in range(5)}
        late = rows.session.isin([day(1), day(2), day(3)])
        rows["observed_at"] = [closes[s] if not is_late else "2026-12-23T00:00:00+00:00" for s, is_late in zip(rows.session, late)]
        rows.to_csv(path, index=False)
        pipeline.write_report(self.workspace)
        report = study_report(self.workspace, day(4))
        self.assertEqual((report["completed_sessions"], report["elapsed_sessions"], report["recovered_sessions"]), (2, 5, 3))
        self.assertEqual({c["cohort"]: c["selected"] for c in report["cohorts"][:2]}, {"market_score": 0, "market_score_recovered_late": 1})


class TimingTests(unittest.TestCase):
    def test_late_means_after_the_next_open_across_a_holiday(self):
        # Wednesday before Thanksgiving; the next open is Friday 14:30 UTC.
        flags = logged_late(["2026-11-25"] * 3, ["2026-11-25T21:30:00+00:00", "2026-11-27T14:29:00+00:00", "2026-11-27T14:30:00+00:00"])
        self.assertEqual(list(flags), [False, False, True])

    def test_a_bar_with_no_price_is_not_cached(self):
        good = frame().set_index("Date")
        bad = good.copy()
        bad.iloc[-1, bad.columns.get_loc("Close")] = np.nan
        answers, calls = [bad, good, bad], []
        def download(*args, **kwargs):
            calls.append(args)
            return answers[len(calls) - 1]
        with tempfile.TemporaryDirectory() as root, patch.object(pipeline, "ROOT", Path(root)), \
                patch("yfinance.download", download), patch("yfinance.set_tz_cache_location"):
            end = SESSIONS[-1] + pd.Timedelta(days=1)
            fetch = lambda: pipeline.fetch_bars("AAA", SESSIONS[0], end)
            self.assertTrue(np.isnan(fetch().Close.iloc[-1]))
            self.assertEqual(fetch().Close.iloc[-1], good.Close.iloc[-1])
            self.assertEqual(fetch().Close.iloc[-1], good.Close.iloc[-1])
            self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
