"""The forward test: frozen model, picks logged in time, and a record that cannot be rewritten."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import ANY, patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pennystock import cli
from pennystock.calendar import sessions_between
from pennystock.lab import backup, events, forward, market, model
from pennystock.tracker import site
from test_lab import SESSIONS, history

CUT, DAY = 300, 330


def close_of(at):
    return pd.Timestamp(f"{SESSIONS[at].date()}T22:00:00Z")


class ForwardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.root = Path(root.name)
        cls.long = pd.concat([history(f"T{k:02d}", k, len(SESSIONS), .05) for k in range(40)], ignore_index=True)
        cls.names = sorted(cls.long.ticker.unique())
        events.panel(cls.long[cls.long.date <= SESSIONS[CUT]])[0].to_parquet(cls.root / "panel.parquet")
        cls.frozen = cls.root / "frozen"
        forward.freeze(cls.frozen, cls.root)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "forward"
        shutil.copytree(self.frozen, self.folder)
        self.bars, self.waits = self.long, []

    def fetch(self, symbols, start, end):
        keep = self.bars.ticker.isin(symbols) & self.bars.date.ge(start) & self.bars.date.lt(end)
        return self.bars[keep].reset_index(drop=True), []

    def log(self, at, **options):
        clock = options.pop("clock", lambda: close_of(at))
        return forward.log_picks(self.folder, symbols=options.pop("symbols", self.names), clock=clock,
                                 fetch=options.pop("fetch", self.fetch), sleep=self.waits.append, **options)

    def test_a_model_is_frozen_once_and_guarded(self):
        rules = forward.registration(self.folder)
        self.assertLessEqual(rules["trained_on"]["last"], str(SESSIONS[CUT - events.HOLD].date()))
        with self.assertRaisesRegex(ValueError, "already holds"):
            forward.freeze(self.folder, self.root)
        original = model.inputs
        with patch.object(model, "inputs", lambda p: original(p) * 1.01), self.assertRaisesRegex(ValueError, "changed since"):
            forward.load(self.folder)
        path = self.folder / "model.joblib"
        path.write_bytes(path.read_bytes() + b"x")
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.log(DAY)

    def test_logged_picks_equal_what_the_full_history_gives(self):
        status = self.log(DAY)
        self.assertEqual(status["state"], "logged")
        rows = forward.logged(self.folder).set_index("ticker")
        panel, _ = events.panel(self.long)
        expected = forward._rank_columns(panel[panel.session == SESSIONS[DAY]], forward.load(self.folder)).set_index("ticker")
        progress = forward.report(self.folder)
        self.assertEqual((progress["state"], progress["logged"], progress["finished"]), ("collecting", 1, 0))
        # 59 more sessions to log, then ten for outcomes and three of grace.
        ahead = sessions_between(SESSIONS[DAY], "2026-12-31")
        self.assertEqual(progress["expected"], str(ahead[59 + 13].date()))
        self.assertGreater(len(rows), 10)
        self.assertEqual(rows.index.tolist(), expected.index.tolist())
        for name in model.RANKINGS:
            np.testing.assert_allclose(rows[name], expected[name].astype(float), rtol=1e-9)
            self.assertEqual(rows[f"pick_{name}"].sum(), rows.alert.sum())
        self.assertEqual(rows.pick_score.tolist(), rows.alert.tolist())

    def test_nothing_is_logged_once_the_next_session_opens(self):
        times = iter([close_of(DAY)] + [pd.Timestamp(f"{SESSIONS[DAY + 1].date()}T14:30:00Z")] * 9)
        self.assertEqual(self.log(DAY, clock=lambda: next(times))["state"], "too_late")
        self.assertEqual((forward.entries(self.folder), (self.folder / "sessions").exists()), ([], False))

    def test_a_second_run_changes_nothing(self):
        self.log(DAY)
        before = {p.name: p.read_bytes() for p in self.folder.rglob("*") if p.is_file() and p.name != "status.json"}
        self.assertEqual(self.log(DAY)["state"], "already_logged")
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.folder.rglob("*") if p.is_file() and p.name != "status.json"})

    def test_missing_prices_are_retried_then_refused(self):
        full, calls = self.long, []
        blank = full[~(full.date.eq(SESSIONS[DAY]) & full.ticker.gt("T05"))]
        def fetch(*args):
            calls.append(1)
            self.bars = full if len(calls) == 5 else blank
            return self.fetch(*args)
        self.assertEqual(self.log(DAY, fetch=fetch)["state"], "prices_unavailable")
        self.assertEqual((len(calls), self.waits, forward.entries(self.folder)), (3, [900, 900], []))
        self.assertEqual(self.log(DAY, fetch=fetch)["state"], "logged")

    def test_stocks_that_never_arrive_count_as_missing(self):
        day, full = SESSIONS[DAY], self.long[self.long.date <= SESSIONS[DAY]]
        number = full.ticker.str[1:].astype(int)
        odd_days = full.date.map({d: n % 2 for n, d in enumerate(SESSIONS)})
        cases = {"all": (full, 1), "same quarter every day": (full[number < 10], .25), "halves on alternate days": (full[number % 2 == odd_days], 0),
                 "nothing": (full.iloc[:0], 0)}
        for label, (bars, expected) in cases.items():
            with self.subTest(label):
                self.assertEqual(forward._coverage(bars, day, self.names), expected)
        self.bars = full[number < 10]
        self.assertEqual((self.log(DAY)["state"], forward.entries(self.folder)), ("prices_unavailable", []))

    def test_outcomes_wait_ten_sessions_and_match_the_frozen_rule(self):
        self.log(DAY)
        rows = forward.logged(self.folder)
        gone, soared = rows.ticker[0], rows.ticker[1]
        self.bars = self.long[~(self.long.ticker.eq(gone) & self.long.date.gt(SESSIONS[DAY + 4]))].copy()
        up = self.bars.ticker.eq(soared) & self.bars.date.gt(SESSIONS[DAY])
        self.bars.loc[up, events.PRICES] *= 30
        self.bars.loc[up, "Volume"] *= 100
        self.assertEqual(self.log(DAY + 9)["settled"], 0)
        # Discovery would no longer list the stock that soared, but it is still followed.
        self.assertEqual(self.log(DAY + 10, symbols=[n for n in self.names if n != soared])["settled"], len(rows) - 1)
        found = pd.read_csv(self.folder / "outcomes.csv").set_index("ticker")
        self.assertNotIn(gone, found.index)
        self.assertGreater(found.return_10d[soared], 5)
        panel, _ = events.panel(self.long)
        expected = panel[panel.session == SESSIONS[DAY]].set_index("ticker")
        same = found.index.drop(soared)
        self.assertEqual(found.reversal[same].tolist(), expected.reversal[same].tolist())

    def test_editing_or_dropping_a_logged_session_is_caught(self):
        for at in (DAY, DAY + 1, DAY + 2):
            self.log(at)
        forward.verify(self.folder)
        log, picks = self.folder / "log.jsonl", self.folder / "sessions" / f"{SESSIONS[DAY + 1].date()}.csv"
        lines, original = log.read_text().splitlines(), picks.read_bytes()
        picks.write_bytes(original.replace(b"True", b"False", 1))
        with self.assertRaisesRegex(ValueError, "was changed"):
            forward.report(self.folder)
        picks.write_bytes(original)
        backdated = json.loads(lines[1]) | {"logged_at": "2020-01-01T00:00:00+00:00"}
        for damaged in ([lines[0], lines[2]], [lines[0], json.dumps(backdated), lines[2]]):
            log.write_text("\n".join(damaged) + "\n")
            with self.assertRaisesRegex(ValueError, "was changed"):
                forward.verify(self.folder)

    def test_the_verdict_comes_once_after_enough_sessions(self):
        with patch.multiple(forward, TARGET=10, BLOCK=5):
            for at in (*range(DAY, DAY + 10), DAY + 15):
                self.log(at)
            early = forward.report(self.folder)
            self.assertEqual((early["state"], early["logged"], early["finished"], early["missed"]), ("provisional", 11, 3, 5))
            self.log(DAY + 21)
            self.assertEqual(forward.report(self.folder)["finished"], 9)
            self.log(DAY + 22)
            final = forward.report(self.folder)
            self.assertEqual((final["state"], final["finished"]), ("final", 10))
            for found in final["comparisons"].values():
                self.assertEqual(found["confirmed"], found["ci"][0] > 0)
            self.assertEqual(site.live_test(self.folder), final)
            self.log(DAY + 23)
            self.assertEqual(forward.report(self.folder), final)

    def test_interval_matches_a_paired_t_test_when_blocks_are_equal(self):
        from scipy.stats import ttest_rel
        rng = np.random.default_rng(4)
        table = pd.DataFrame({"hits_a": rng.binomial(20, .6, 60), "known_a": 20, "hits_b": rng.binomial(20, .4, 60), "known_b": 20})
        blocks = table.groupby(np.arange(60) // 10).sum()
        expected = ttest_rel(blocks.hits_a / 200, blocks.hits_b / 200).confidence_interval()
        found = forward.paired(table, "a", "b")
        np.testing.assert_allclose(found["ci"], [expected.low, expected.high])

    def test_universe_keeps_cheap_and_unpriced_common_stock_only(self):
        kinds = {"AAA": "common_share", "BBB": "common_share", "CCC": "warrant", "DDD": "ADR/ADS", "OLD": "common_share"}
        seen = [("AAA", "2026-12-22", 9.9), ("AAA", "2026-12-18", 30), ("BBB", "2026-12-22", 10.1), ("CCC", "2026-12-22", 1),
                ("DDD", "2026-12-22", None), ("OLD", "2026-12-18", 1)]
        (self.folder / "candidates.json").write_text(json.dumps({
            "schema_version": 1, "identities": [{"symbol": s, "security_type": k} for s, k in kinds.items()],
            "observations": [{"ticker": t, "as_of": d, "latest_price": p} for t, d, p in seen]}))
        self.assertEqual(forward.universe(self.folder), ["AAA", "DDD"])

    def test_a_forward_failure_never_reaches_the_daily_job(self):
        (self.folder / "briefing.md").write_text("Briefing\n")
        for name, value in (("last_saved", lambda: "2026-12-22"), ("KEY_FILE", self.folder / "registration.json")):
            patcher = patch.object(backup, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        with patch.object(forward, "FORWARD_DIR", self.folder), patch.object(forward, "log_picks", side_effect=OSError("offline")):
            self.assertEqual(cli._log_model_picks(self.folder)["state"], "failed")
        self.assertIn("Model picks: failed", (self.folder / "briefing.md").read_text())
        with patch.object(forward, "FORWARD_DIR", self.folder), patch.object(forward, "log_picks", return_value={"state": "logged", "picks": 31}) as call:
            cli._log_model_picks(self.folder)
        call.assert_called_once_with(workspace=self.folder, attempts=3, saved=backup.saved_session, fetch=ANY)
        self.assertIn("Model picks: logged 31", (self.folder / "briefing.md").read_text())
        self.assertIn("Backup holds prices through: 2026-12-22", (self.folder / "briefing.md").read_text())
        with patch.object(forward, "FORWARD_DIR", self.folder / "none"):
            self.assertIsNone(cli._log_model_picks(self.folder))


class FetchTests(unittest.TestCase):
    def test_a_failing_chunk_is_reported_without_losing_the_others(self):
        def fetch(chunk, start, end):
            if chunk[0] == "S100":
                raise OSError("rate limited")
            return pd.DataFrame({"ticker": chunk, "date": SESSIONS[0]})
        waits = []
        frame, failed = market.fetch_bars([f"S{k:03d}" for k in range(250)], "a", "b", fetch, waits.append)
        self.assertEqual((len(frame), [f["chunk"] for f in failed], waits), (150, [1], [15, 30]))


if __name__ == "__main__":
    unittest.main()
