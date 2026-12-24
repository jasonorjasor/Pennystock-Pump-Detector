"""One company file a quarter, never without an address, and the same numbers as the test that was passed."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pennystock import reports
from pennystock.lab import statements
from test_statements import number, quarter

CONTACT = "someone@example.test"


class ReportTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.root = Path(held.name)
        self.folder = self.root / "filings"
        self.folder.mkdir()
        (self.folder / "contact.txt").write_text(CONTACT)
        (self.folder / "companies.json").write_text(json.dumps({"LOW": 1, "LOW-B": 1, "FINE": 2, "NONE": 3}))
        self.asked = []
        numbers = [number(a, tag, v, qtrs=q) for a, cash in (("a", 200), ("b", 9000)) for tag, v, q in
                   (("CashAndCashEquivalentsAtCarryingValue", cash, 0), ("NetCashProvidedByUsedInOperatingActivities", -300, 1))]
        numbers += [number(a, "WeightedAverageNumberOfSharesOutstandingBasic", v, ddate=d, qtrs=1, uom="shares")
                    for a, now in (("a", 239), ("b", 110)) for v, d in ((now, 20240331), (100, 20230331))]
        self.file = quarter(self.root, [("a", 1, 20240331, 20240510), ("b", 2, 20240331, 20240511)], numbers).read_bytes()

    def get(self, url, contact):
        self.assertEqual(contact, CONTACT)
        self.asked.append(url.split("/")[-1])
        return self.file

    def refuse(self, url, contact):
        self.asked.append(url.split("/")[-1])
        raise PermissionError(f"403 {contact}")

    def test_one_file_a_quarter_a_week_after_it_ends(self):
        for day in pd.date_range("2024-07-08", "2025-01-06"):
            reports.update(self.folder, self.get, day)
        self.assertEqual(self.asked, ["2024q2.zip", "2024q3.zip"])
        self.assertEqual(reports.update(self.folder, self.get, "2025-01-07"), "up to date")
        self.assertEqual(reports.update(self.folder, self.get, "2025-01-08"), "updated")
        self.assertFalse((self.folder / "reports.zip").exists())

    def test_a_refusal_waits_a_week_and_never_shows_the_address(self):
        states = [reports.update(self.folder, self.refuse, day) for day in pd.date_range("2024-07-08", "2024-07-21")]
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(states[:2], ["failed (PermissionError)", "asked on 2024-07-08, waiting"])
        self.assertNotIn("@", " ".join(states) + (self.folder / "reports.json").read_text())

    def test_nothing_is_asked_without_an_address_or_a_company_list(self):
        (self.folder / "companies.json").unlink()
        self.assertEqual(reports.update(self.folder, self.get, "2024-07-08"), "waiting for the company list")
        (self.folder / "contact.txt").unlink()
        self.assertEqual(reports.update(self.folder, self.get, "2024-07-08"), "not set up")
        self.assertEqual(self.asked, [])
        self.assertIsNone(reports.recent(pd.Timestamp("2024-07-08"), self.folder))

    def test_the_words_and_who_was_left_out(self):
        reports.update(self.folder, self.get, "2024-07-08")
        found = reports.recent(pd.Timestamp("2024-07-08"), self.folder)
        said = {"cash_short": "Had cash for about 2 months at the pace it was spending (March 2024)",
                "more_shares": "Had 2.3 times as many shares as a year before (March 2024)"}
        self.assertEqual(found, {"through": "2024-06-30", "stocks": {"LOW": said, "LOW.B": said, "FINE": {}}})
        # Numbers older than 270 days are not used.
        self.assertEqual(reports.recent(pd.Timestamp("2024-12-27"), self.folder)["stocks"], {})
        row = lambda **v: pd.Series({"period": pd.Timestamp("2024-03-31")} | v)  # noqa: E731
        self.assertIn("less than a month", reports._words("cash_short", row(months=.4)))
        self.assertIn("more than 10 times", reports._words("more_shares", row(growth=8461)))

    def test_one_day_gives_the_same_signs_as_the_test_on_past_days(self):
        rng, rows = np.random.default_rng(3), []
        for cik in range(1, 200):
            for end in pd.date_range("2023-09-30", "2024-06-30", freq="QE"):
                if rng.random() < .8:
                    rows.append({"cik": cik, "sic": 1.0, "filed": end + pd.Timedelta(days=int(rng.integers(20, 90))), "period": end - pd.offsets.MonthEnd(3 * int(rng.random() < .1)),
                                 "months": rng.choice([2., 9., np.nan]), "owned": 1., "sales": True, "growth": rng.choice([1., 2., np.nan])})
        table = pd.DataFrame(rows).astype({"sales": "boolean"})
        table[table.filed < "2024-07-01"].to_parquet(self.folder / "reports_2024Q2.parquet")
        table[table.filed >= "2024-07-01"].to_parquet(self.folder / "reports_2024Q3.parquet")
        companies = {f"T{c}": c for c in range(1, 200)}
        (self.folder / "companies.json").write_text(json.dumps(companies))
        for day in ("2024-08-15", "2024-10-10"):
            days = pd.DataFrame({"session": pd.DatetimeIndex([day] * 199), "ticker": list(companies)}).astype({"session": table.filed.dtype})
            lab = statements.attach(days, statements.flags(table), companies).set_index("ticker")[list(reports.SIGNS)]
            want = {t: {n for n in reports.SIGNS if r[n] is not pd.NA and r[n]} for t, r in lab.iterrows() if r.notna().any()}
            self.assertEqual({t: set(s) for t, s in reports.recent(pd.Timestamp(day), self.folder)["stocks"].items()}, want)
            self.assertGreater(len(want), 100)


if __name__ == "__main__":
    unittest.main()
