"""The backup: prices saved elsewhere, sealed, and turned into the picks this computer would have logged."""
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pennystock.lab import backup, events, forward
from test_forward import CUT, DAY, close_of
from test_lab import SESSIONS, history


def name(at):
    return str(SESSIONS[at].date())


class BackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.root = Path(root.name)
        cls.long = pd.concat([history(f"T{k:02d}", k, len(SESSIONS), .05) for k in range(40)], ignore_index=True)
        cls.names = sorted(cls.long.ticker.unique())
        events.panel(cls.long[cls.long.date <= SESSIONS[CUT]])[0].to_parquet(cls.root / "panel.parquet")
        forward.freeze(cls.root / "frozen", cls.root)
        cls.key = cls.root / "backup.key"
        cls.public = backup.make_key(cls.key)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.uploads, self.files = [], {}

    def fetch(self, symbols, start, end):
        keep = self.long.ticker.isin(symbols) & self.long.date.ge(start) & self.long.date.lt(end)
        return self.long[keep].reset_index(drop=True), []

    def capture(self, at, **options):
        return backup.capture(self.temp / "out", symbols=self.names, fetch=options.pop("fetch", self.fetch), sleep=lambda s: None,
                              clock=options.pop("clock", lambda: close_of(at)), public_key=self.public)

    def upload(self, at, received=None, branch="main", fork=False, expired=False):
        """Capture a session and file it the way GitHub would."""
        self.assertEqual(self.capture(at)["state"], "saved")
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as archive:
            for path in (self.temp / "out").iterdir():
                archive.write(path, path.name)
        number = len(self.uploads) + 1
        self.files[number] = packed.getvalue()
        self.uploads.append({"id": number, "name": f"session-{name(at)}", "expired": expired, "created_at": received or close_of(at).isoformat(),
                             "workflow_run": {"id": 900 + number, "head_branch": branch, "repository_id": 1, "head_repository_id": 2 if fork else 1}})

    def github(self, path):
        if path.endswith("/zip"):
            return self.files[int(path.split("/")[-2])]
        wanted = path.split("name=")[1].split("&")[0] if "name=" in path else None
        return json.dumps({"artifacts": [a for a in self.uploads if wanted in (None, a["name"])]}).encode()

    def saved(self, session):
        return backup.saved_session(session, self.key, self.github)

    def log(self, folder, at, saved=None):
        return forward.log_picks(folder, symbols=self.names, clock=lambda: close_of(at), fetch=self.fetch, sleep=lambda s: None, saved=saved)

    def start(self, label):
        """A test already under way, so earlier sessions are not looked for."""
        folder = self.temp / label
        shutil.copytree(self.root / "frozen", folder)
        self.log(folder, DAY)
        return folder

    def test_a_saved_session_is_sealed_and_keeps_only_cheap_stocks(self):
        result = self.capture(DAY)
        sealed = (self.temp / "out" / "session.bin").read_bytes()
        self.assertNotIn(b"PAR1", sealed)
        bars = pd.read_parquet(io.BytesIO(backup.unseal(sealed, self.key)))
        last = self.long[self.long.date.eq(SESSIONS[DAY])].set_index("ticker").Close
        self.assertEqual(sorted(bars.ticker.unique()), sorted(last.index[last <= 10]))
        self.assertEqual((result["session"], result["tickers"], str(bars.date.max().date())), (name(DAY), bars.ticker.nunique(), name(DAY)))
        self.assertEqual(json.loads((self.temp / "out" / "manifest.json").read_text()), result)
        with self.assertRaisesRegex(ValueError, "already exists"):
            backup.make_key(self.key)

    def test_incomplete_or_late_prices_are_not_saved(self):
        blank = self.long[~(self.long.date.eq(SESSIONS[DAY]) & self.long.ticker.gt("T05"))]
        result = self.capture(DAY, fetch=lambda names, start, end: (blank[blank.date.lt(end)], []))
        self.assertEqual(result["state"], "prices_unavailable")
        # Every dear stock is priced, but few of the cheap ones the live test needs.
        dear = self.long[self.long.ticker.lt("T20")].copy()
        dear[events.PRICES] *= 1000
        dear["ticker"] = "D" + dear.ticker
        many = pd.concat([dear, dear.assign(ticker="E" + dear.ticker), blank], ignore_index=True)
        result = self.capture(DAY, fetch=lambda names, start, end: (many[many.date.lt(end)], []))
        self.assertEqual(result["state"], "prices_unavailable")
        # A third of the list never arrives at all. The rest is perfect.
        result = self.capture(DAY, fetch=lambda names, start, end: (self.long[self.long.ticker.gt("T13") & self.long.date.lt(end)], []))
        self.assertEqual(result["state"], "prices_unavailable")
        times = iter([close_of(DAY)] + [pd.Timestamp(f"{name(DAY + 1)}T14:30:00Z")] * 5)
        self.assertEqual(self.capture(DAY, clock=lambda: next(times))["state"], "too_late")
        self.assertFalse((self.temp / "out").exists())

    def test_only_the_first_upload_from_the_main_branch_counts(self):
        early = f"{name(DAY)}T21:31:00Z"
        self.upload(DAY, f"{name(DAY)}T23:40:00Z")
        self.upload(DAY, f"{name(DAY)}T22:10:00Z")
        for stranger in ({"fork": True}, {"branch": "other"}, {"expired": True}):
            self.upload(DAY, early, **stranger)
        self.assertEqual(self.saved(name(DAY))["run"], 902)
        self.assertIsNone(self.saved(name(DAY + 1)))
        self.assertEqual(backup.last_saved(self.github), name(DAY))
        self.files[2] = self.files[2].replace(name(DAY).encode(), name(DAY + 1).encode())
        with self.assertRaises((ValueError, zipfile.BadZipFile)):
            self.saved(name(DAY))

    def test_missed_sessions_get_the_picks_they_would_have_had(self):
        on, off = self.start("on"), self.start("off")
        for at in (DAY + 1, DAY + 2, DAY + 3):
            self.log(on, at)
        self.upload(DAY + 1)
        self.upload(DAY + 2)
        status = self.log(off, DAY + 3, self.saved)
        self.assertEqual((status["state"], status["recovered"]), ("logged", [name(DAY + 1), name(DAY + 2)]))
        pd.testing.assert_frame_equal(forward.logged(on), forward.logged(off))
        self.assertEqual([e.get("source") for e in forward.entries(off)], [None, "backup", "backup", None])
        progress = forward.report(off)
        self.assertEqual((progress["logged"], progress["missed"], progress["recovered"]), (4, 0, 2))

    def test_prices_that_arrived_after_the_open_are_refused(self):
        folder = self.start("late")
        self.upload(DAY + 1, f"{name(DAY + 2)}T14:30:00Z")
        self.assertEqual(self.log(folder, DAY + 2, self.saved)["recovered"], [])
        self.assertEqual(forward.report(folder)["missed"], 1)

    def test_nothing_is_added_behind_a_logged_session(self):
        folder = self.start("behind")
        self.log(folder, DAY + 2)
        self.upload(DAY + 1)
        self.assertEqual(self.log(folder, DAY + 3, self.saved)["recovered"], [])
        self.assertEqual([e["session"] for e in forward.entries(folder)], [name(DAY), name(DAY + 2), name(DAY + 3)])

    def test_an_unreachable_backup_does_not_cost_todays_session(self):
        folder = self.start("offline")
        def offline(session):
            raise RuntimeError("GitHub did not answer")
        status = self.log(folder, DAY + 2, offline)
        self.assertEqual((status["state"], status["backup_error"]), ("logged", "RuntimeError: GitHub did not answer"))

    def test_changing_the_arrival_time_is_caught(self):
        folder = self.start("edited")
        self.upload(DAY + 1)
        self.log(folder, DAY + 2, self.saved)
        log = folder / "log.jsonl"
        lines = log.read_text().splitlines()
        lines[1] = json.dumps(json.loads(lines[1]) | {"received_at": "2020-01-01T00:00:00+00:00"})
        log.write_text("\n".join(lines) + "\n")
        with self.assertRaisesRegex(ValueError, "was changed"):
            forward.verify(folder)


if __name__ == "__main__":
    unittest.main()
