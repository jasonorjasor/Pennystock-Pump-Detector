"""The registry's compressed history, and a hosted run that only does what is still missing."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock import cli, cloud
from pennystock.discovery import _empty, read_registry, save_registry
from pennystock.lab import backup, forward
from pennystock.storage import save_csv, save_json


def registry(days=("2026-12-18", "2026-12-22")):
    state = _empty()
    for day in days:
        for ticker in ("AAA", "BBB"):
            state["identities"].append({"symbol": ticker, "security_type": "common_share", "retrieved_at": f"{day}T22:00:00+00:00"})
            state["observations"].append({"ticker": ticker, "as_of": day, "latest_price": 1.1 + len(ticker) / 3, "return_5d": None})
    state["candidates"].append({"ticker": "AAA", "state": "approved"})
    return state


class RegistryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def stamps(self):
        return {p.name: p.stat().st_mtime_ns for p in (self.folder / "discovery").iterdir()}

    def test_an_old_single_file_is_read_and_then_split_without_loss(self):
        save_json(self.folder / "candidates.json", registry())
        state = read_registry(self.folder)
        self.assertEqual(state, registry())
        save_registry(self.folder, state)
        self.assertEqual(read_registry(self.folder), registry())
        small = json.loads((self.folder / "candidates.json").read_text())
        self.assertNotIn("observations", small)
        self.assertEqual(sorted(small["files"]), sorted(self.stamps()))

    def test_saving_again_leaves_finished_days_alone(self):
        save_registry(self.folder, registry())
        before = self.stamps()
        state = read_registry(self.folder)
        state["observations"].append({"ticker": "AAA", "as_of": "2026-12-29", "latest_price": 2.0})
        save_registry(self.folder, state)
        after = self.stamps()
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertEqual(set(after) - set(before), {"observations_2026-12-29.json.gz"})

    def test_changed_history_is_refused(self):
        save_registry(self.folder, registry())
        a, b = (self.folder / "discovery" / f"observations_{d}.json.gz" for d in ("2026-12-18", "2026-12-22"))
        a.write_bytes(b.read_bytes())
        with self.assertRaisesRegex(ValueError, "was changed"):
            read_registry(self.folder)


class CloudTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runs = Path(temp.name)
        self.workspace = self.runs / "observatory_v2"
        self.day, self.calls = pd.Timestamp("2026-12-22"), []  # A Tuesday.
        self.logged, self.works = [], True
        save_registry(self.workspace, registry())
        for target, name, value in (
                (cloud, "RUNS", self.runs), (cloud, "completed_session", lambda: self.day),
                (forward, "entries", lambda folder: [{"session": s} for s in self.logged]),
                (cli, "daily", self.daily), (cli, "_log_model_picks", self.picks)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ("discover", "revalidate"):
            patcher = patch(f"pennystock.discovery.{name}", side_effect=lambda w, n=name: self.calls.append(n) or {"cached": self.calls.count(n) > 1})
            patcher.start()
            self.addCleanup(patcher.stop)

    def scan(self, *states):
        save_csv(self.workspace / "observations.csv", pd.DataFrame(
            {"session": str(self.day.date()), "ticker": [f"T{i}" for i in range(len(states))], "scan_status": states}))

    def daily(self, workspace, watchlist, attempts):
        self.calls.append(f"daily x{attempts}")
        self.scan(*(["no_signal", "alert", "stale"] if self.works else ["invalid"] * 3))
        if self.works:
            self.logged.append(str(self.day.date()))

    def picks(self, workspace, attempts):
        self.calls.append("picks")
        self.logged.append(str(self.day.date()))

    def test_a_finished_session_is_not_repeated(self):
        first = cloud.run(self.workspace)
        self.assertEqual((first["state"], first["did"]), ("complete", ["daily", "discovery"]))
        self.assertEqual(cloud.run(self.workspace)["did"], [])
        self.assertEqual(self.calls, ["daily x1", "discover", "discover"])
        self.assertTrue(json.loads((self.runs / "cloud.json").read_text())["done"])

    def test_an_unfinished_session_waits_and_only_the_last_try_fails(self):
        self.works = False
        self.assertEqual(cloud.run(self.workspace)["state"], "waiting")
        self.assertEqual(cloud.run(self.workspace, last_try=True)["state"], "partial")
        self.assertEqual(self.calls, ["daily x1", "daily x1"])
        self.assertFalse(json.loads((self.runs / "cloud.json").read_text())["done"])

    def test_a_day_without_any_run_is_reported_once(self):
        self.day = pd.Timestamp("2026-12-17")
        cloud.run(self.workspace)
        self.day = pd.Timestamp("2026-12-18")
        self.assertEqual(cloud.run(self.workspace)["skipped"], [])
        self.day = pd.Timestamp("2026-12-23")  # The 21st and 22nd had no run; the 19th and 20th are a weekend.
        late = cloud.run(self.workspace)
        self.assertEqual((late["state"], late["skipped"], late["done"]), ("partial", ["2026-12-21", "2026-12-22"], True))
        self.assertEqual(cloud.run(self.workspace)["state"], "complete")

    def test_a_saved_scan_is_kept_when_only_the_picks_are_missing(self):
        self.day = pd.Timestamp("2026-12-23")
        self.scan("no_signal", "no_signal", "stale")
        self.assertEqual(cloud.run(self.workspace)["did"], ["picks"])
        self.assertEqual(self.calls, ["picks"])

    def test_friday_also_revalidates(self):
        self.day = pd.Timestamp("2026-12-18")
        self.assertEqual(cloud.run(self.workspace)["did"], ["daily", "discovery", "revalidation"])

    def test_the_backup_is_only_used_where_its_key_is(self):
        for held in (True, False):
            with patch.object(backup, "KEY_FILE", self.runs / "key"), patch.object(forward, "FORWARD_DIR", self.runs), \
                    patch.object(backup, "last_saved", return_value="2026-12-22") as asked, \
                    patch.object(forward, "log_picks", return_value={"state": "logged"}) as call:
                (self.runs / "registration.json").write_text("{}")
                (self.workspace / "briefing.md").write_text("Briefing\n")
                (self.runs / "key").write_text("x") if held else (self.runs / "key").unlink()
                LOG(self.workspace, attempts=1)
            self.assertEqual(call.call_args.kwargs["saved"], backup.saved_session if held else None)
            self.assertEqual((asked.called, call.call_args.kwargs["attempts"]), (held, 1))

    def test_two_computers_are_compared_only_on_their_own_scans(self):
        def rows(attempt, score):
            return pd.DataFrame({"session": ["2026-12-21", "2026-12-22", "2026-12-22"], "ticker": ["AAA", "AAA", "BBB"], "attempt_id": ["shared", attempt, attempt],
                                 "scan_status": ["alert", "no_signal", "alert"], "pump_score": [60, 10, score]})
        other = self.runs / "other"
        save_csv(self.workspace / "observations.csv", rows("home", 70))
        save_csv(other / "observatory_v2" / "observations.csv", rows("cloud", 55))
        picks = {self.runs / "forward_v1": ["AAA", "BBB"], other / "forward_v1": ["BBB", "CCC"]}
        with patch.object(forward, "logged", lambda folder: pd.DataFrame({"session": "2026-12-22", "ticker": picks[folder], "pick_boosted": True})):
            found = cloud.compare(other, self.runs)
        self.assertEqual(found["scans"], [{"session": "2026-12-22", "tickers": 2, "same": 1, "different": ["BBB"]}])
        self.assertEqual(found["picks"], [{"session": "2026-12-22", "ours": 2, "theirs": 2, "in_both": 1}])


LOG = cli._log_model_picks  # Before any test replaces it.

if __name__ == "__main__":
    unittest.main()
