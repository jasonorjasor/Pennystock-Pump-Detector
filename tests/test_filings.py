"""SEC filings: no future data, no unasked requests, and a pass mark that finds real effects only."""
import gzip
import json
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock.calendar import sessions_between
from pennystock.lab import filings, model

SESSIONS = sessions_between("2024-07-01", "2026-12-08")
CONTACT = "someone@example.test"
INDEX = b"""Description: Master Index
CIK|Company Name|Form Type|Date Filed|Filename
--------------------------------------------------------------------------------
11|ALPHA INC|424B5|2024-08-06|edgar/data/11/a.txt
11|ALPHA INC|8-K|2024-08-07|edgar/data/11/b.txt
99|OTHER CO|S-1|2024-08-07|edgar/data/99/c.txt
"""


def filed(*rows):
    table = pd.DataFrame(rows, columns=["ticker", "form", "filed"])
    return table.assign(filed=pd.to_datetime(table.filed))


def rows(ticker, sessions=SESSIONS):
    return pd.DataFrame({"session": sessions, "ticker": ticker})


class TimingTests(unittest.TestCase):
    def test_a_filing_counts_from_the_next_session_and_then_expires(self):
        table = filed(("A", "10-Q", "2024-07-01"), ("A", "424B5", "2024-08-06"), ("A", "424B5", "2024-08-10"))
        out = filings.attach(rows("A"), table).set_index("session")
        self.assertFalse(out.selling["2024-08-06"])
        self.assertTrue(out.selling["2024-08-07"])
        # The second was dated on a Saturday, so it counts for ten sessions from Monday the 12th.
        self.assertEqual(list(out.index[out.selling]), list(sessions_between("2024-08-07", "2024-08-23")))
        self.assertTrue(filings.attach(rows("A"), table, same_day=True).set_index("session").selling["2024-08-06"])

    def test_an_older_window_starts_where_the_newer_one_ends(self):
        table = filed(("A", "10-Q", "2024-07-01"), ("A", "S-1", "2024-08-06"))
        sign = {"registered": (("S-1",), 30, 1)}
        new, old = (filings.attach(rows("A"), table, signs=sign, age=age).set_index("session").registered for age in (0, 30))
        self.assertEqual((new.sum(), old.sum(), (new & old).sum()), (30, 30, 0))
        self.assertGreater(old[old].index.min(), new[new].index.max())

    def test_serial_selling_needs_three_separate_days(self):
        table = filed(("A", "10-Q", "2024-07-01"), ("A", "424B5", "2024-08-06"), ("A", "424B5", "2024-08-06"),
                      ("A", "424B4", "2024-09-03"), ("A", "424B5", "2024-10-01"))
        out = filings.attach(rows("A"), table).set_index("session")
        self.assertFalse(out.serial["2024-10-01"])
        self.assertTrue(out.serial["2024-10-02"])

    def test_unmatched_companies_and_days_before_the_first_filing_are_left_out(self):
        table = filed(("A", "10-Q", "2024-09-03"))
        out = filings.attach(pd.concat([rows("A"), rows("B")]), table)
        self.assertEqual(set(out.ticker), {"A"})
        self.assertEqual(str(out.session.min().date()), "2024-09-04")

    def test_later_filings_never_change_earlier_rows(self):
        table = filed(("A", "10-Q", "2024-07-01"), ("A", "S-1", "2024-08-06"), ("A", "424B4", "2024-10-01"), ("A", "NT 10-Q", "2024-11-14"))
        cut = pd.Timestamp("2024-10-01")
        everything = filings.attach(rows("A"), table)
        earlier = filings.attach(rows("A", SESSIONS[SESSIONS <= cut]), table[table.filed < cut])
        pd.testing.assert_frame_equal(everything[everything.session <= cut].reset_index(drop=True), earlier)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.asked, held = [], tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name)

    def get(self, url, contact):
        self.asked.append(url)
        if url.endswith(".json"):
            return json.dumps({"0": {"cik_str": 11, "ticker": "ALP-A", "title": "Alpha"}, "1": {"cik_str": 99, "ticker": "OTH", "title": "Other"}}).encode()
        return gzip.compress(INDEX)

    def run_download(self, contact=CONTACT, get=None):
        return filings.download(contact, ["ALP.A", "GONE"], "2023-12-01", self.folder, get or self.get, sleep=lambda s: None)

    def test_nothing_is_sent_without_a_contact(self):
        for contact in (None, "", "nobody"):
            with self.assertRaises(ValueError):
                self.run_download(contact)
        self.assertEqual(self.asked, [])

    def test_keeps_only_our_companies_resumes_and_never_saves_the_contact(self):
        self.assertEqual(self.run_download()["downloaded"], 2)
        self.assertEqual(self.run_download()["downloaded"], 0)
        self.assertEqual(len(self.asked), 3)
        table = filings.load(self.folder)
        self.assertEqual(set(table.ticker), {"ALP.A"})
        self.assertEqual(sorted(table.form.unique()), ["424B5", "8-K"])
        for path in self.folder.rglob("*"):
            if path.is_file():
                self.assertNotIn(CONTACT.encode(), path.read_bytes())

    def test_a_refusal_stops_the_run(self):
        def refuse(url, contact):
            self.asked.append(url)
            raise urllib.error.URLError("403 Forbidden")
        with self.assertRaises(urllib.error.URLError):
            self.run_download(get=refuse)
        self.assertEqual(len(self.asked), 1)


def market(effect, seed=5, stocks=160):
    """Quiet days for made-up stocks, where `selling` raises the fall rate by `effect`."""
    rng = np.random.default_rng(seed)
    sessions = SESSIONS[::3]
    days = pd.DataFrame({"session": np.repeat(sessions, stocks), "ticker": np.tile([f"T{k}" for k in range(stocks)], len(sessions))})
    n = len(days)
    days["prior_volatility"], days["quiet"], days["known"] = rng.lognormal(-3, .5, n), rng.random(n) < .8, True
    days["selling"] = rng.random(n) < .08
    base = .08 + .8 * days.prior_volatility.clip(upper=.3)
    days["boosted"] = np.where(days.session >= "2025-07-01", base, np.nan)
    days["reversal"] = rng.random(n) < base + effect * days.selling
    days["return_10d"] = rng.normal(0, .1, n)
    return days


class JudgeTests(unittest.TestCase):
    def test_a_real_effect_passes_and_no_effect_fails(self):
        found = filings.judge(market(.15), "selling")
        self.assertTrue(found["useful"], found["passed"])
        self.assertAlmostEqual(found["like_model"]["gap"], .15, delta=.04)
        self.assertFalse(filings.judge(market(0), "selling")["useful"])

    def test_a_sign_that_only_marks_jumpy_stocks_fails(self):
        days = market(0)
        rank = days.prior_volatility.rank(pct=True)
        # Filers here are the most volatile stocks, always or usually, which price already shows.
        for sign in (rank > .92, np.random.default_rng(5).random(len(days)) < .9 * rank ** 8):
            days["selling"] = sign
            found = filings.judge(days, "selling")
            self.assertGreater(found["quiet"]["fell"], 1.3 * found["quiet"]["others_fell"])
            self.assertFalse(found["passed"]["beyond_swings"] or found["passed"]["beyond_model"])

    def test_the_model_uses_filings_only_when_they_carry_news(self):
        rng = np.random.default_rng(3)
        for effect, useful in ((.35, True), (0, False)):
            days = market(effect, stocks=60)
            for name in model.FEATURES:
                if name not in days:
                    days[name] = rng.lognormal(0, 1, len(days))
            for name in filings.SIGNS:
                days[name] = days[name] if name in days else rng.random(len(days)) < .05
            days["alert"] = rng.random(len(days)) < .05
            with unittest.mock.patch.object(model, "MIN_SESSIONS", 60), unittest.mock.patch.object(model.splits, "__defaults__", ("2026-07-01",)):
                self.assertEqual(filings.compare_models(days)["useful"], useful)


if __name__ == "__main__":
    unittest.main()
