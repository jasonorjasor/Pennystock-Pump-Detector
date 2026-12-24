"""One request a day to the SEC, none without an address, and the same timing as the test that was passed."""
import gzip
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock import sec
from pennystock.calendar import sessions_between
from pennystock.lab import filings

CONTACT = "someone@example.test"
FORMS = ["S-1", "F-1/A", "NT 10-Q", "424B5", "8-K"]


class SecTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name) / "filings"
        self.folder.mkdir()
        (self.folder / "contact.txt").write_text(CONTACT + "\n")
        rng = np.random.default_rng(4)
        dates = sessions_between("2026-08-03", "2027-04-30")
        self.all = pd.DataFrame({"cik": rng.integers(1, 60, 1500), "form": rng.choice(FORMS, 1500), "filed": rng.choice(dates, 1500)}).drop_duplicates()
        self.asked, self.today = [], None

    def get(self, url, contact):
        """The SEC as it would answer on `today`: lists hold filings up to the day before."""
        self.assertEqual(contact, CONTACT)
        self.asked.append((str(self.today.date()), url))
        if url.endswith("company_tickers.json"):
            return json.dumps({str(i): {"cik_str": i, "ticker": f"A{i}" if i != 5 else "A5-B", "title": "x"} for i in range(1, 50)}).encode()
        year, quarter = url.split("/")[-3], url.split("/")[-2][-1]
        rows = self.all[(self.all.filed < self.today) & (self.all.filed.dt.year == int(year)) & (self.all.filed.dt.quarter == int(quarter))]
        body = "".join(f"{r.cik}|NAME|{r.form}|{r.filed.date()}|path\n" for r in rows.itertuples())
        return gzip.compress(("Description\nCIK|Company Name|Form Type|Date Filed|Filename\n-------\n" + body).encode())

    def update(self, day, get=None):
        self.today = pd.Timestamp(day)
        return sec.update(self.today, self.folder, get or self.get, sleep=lambda s: None, today=self.today.date())

    def test_one_request_a_day_is_enough_across_two_quarters_even_with_days_off(self):
        days = sessions_between("2026-12-01", "2027-04-09")
        # The computer was off on some days, among them the first of a quarter.
        days = days[(np.random.default_rng(2).random(len(days)) > .15) & (days != "2027-04-01")]
        self.assertEqual(self.update(days[0]), "updated")
        self.assertEqual(len(self.asked), 2)  # Only the first run: the company list and this quarter.
        registered, late = self.all[self.all.form.isin(filings.SIGNS["registered"][0]) & self.all.cik.lt(50)], 0
        for day in days[1:]:
            self.assertEqual(self.update(day), "updated")
            self.assertEqual(self.update(day), "already asked today")
            found, span = sec.recent(day, self.folder), sessions_between(day - pd.Timedelta(days=60), day)
            mine = {s["cik"]: s["registered"] for s in found["stocks"].values() if "registered" in s}
            window = registered[(registered.filed >= span[-31]) & (registered.filed < day)]
            newest = window.groupby("cik").filed.max().dt.strftime("%Y-%m-%d").to_dict()
            if found["through"] == str(span[-2].date()):
                self.assertEqual(mine, newest)
            else:  # Behind, but never claiming more than it has.
                late += 1
                self.assertLessEqual(set(window[window.filed <= found["through"]].cik), set(mine))
                self.assertTrue(all(d <= newest[c] for c, d in mine.items()))
        per_day = pd.Series([d for d, _ in self.asked]).value_counts()
        self.assertEqual(per_day.drop(str(days[0].date())).max(), 1)
        self.assertLess(late, 9)  # When the company list or last quarter's list took its turn.
        self.assertGreater(late, 0)

    def test_the_timing_is_the_one_that_was_tested(self):
        day = pd.Timestamp("2026-12-15")
        self.update(day)
        found = sec.recent(day, self.folder)["stocks"]
        table = self.all[(self.all.cik < 50) & (self.all.filed < day)].assign(ticker=lambda t: "A" + t.cik.astype(str))
        tested = filings.attach(pd.DataFrame({"session": day, "ticker": sorted(table.ticker.unique())}), table)
        self.assertGreater(tested.registered.sum(), 3)
        self.assertLess(tested.registered.sum(), len(tested))
        for name in sec.SHOWN:
            self.assertEqual(filings.SIGNS[name][1:], (sec.WINDOW, 1))
            self.assertEqual({t for t, s in found.items() if name in s}, {t.replace("A5", "A5.B") if t == "A5" else t for t in tested.ticker[tested[name]]})

    def test_nothing_is_asked_without_an_address(self):
        for text in ("", "nobody", "a@b\nc@d", None):
            (self.folder / "contact.txt").unlink(missing_ok=True)
            if text is not None:
                (self.folder / "contact.txt").write_text(text)
            self.assertEqual(self.update("2026-12-15"), "not set up")
        self.assertEqual(self.asked, [])
        self.assertIsNone(sec.recent(pd.Timestamp("2026-12-15"), self.folder))

    def test_a_refusal_is_not_retried_that_day_and_older_filings_stay_for_a_week(self):
        self.update("2026-12-14")

        def refuse(url, contact):
            self.asked.append(("refused", url))
            raise urllib.error.HTTPError(url, 403, f"Forbidden for {contact}", None, None)
        self.assertEqual(self.update("2026-12-15", refuse), "failed (HTTPError 403)")
        self.assertEqual(self.update("2026-12-15", refuse), "already asked today")
        self.assertEqual(sum(d == "refused" for d, _ in self.asked), 1)
        self.assertEqual(sec.recent(pd.Timestamp("2026-12-15"), self.folder)["through"], "2026-12-11")
        self.assertIsNone(sec.recent(pd.Timestamp("2026-12-29"), self.folder))

    def test_the_address_is_only_in_its_own_file(self):
        self.update("2026-12-14")
        for path in self.folder.iterdir():
            self.assertEqual(CONTACT.encode() in path.read_bytes(), path.name == "contact.txt")
        self.assertNotIn(CONTACT, json.dumps(sec.recent(pd.Timestamp("2026-12-14"), self.folder)))


if __name__ == "__main__":
    unittest.main()
