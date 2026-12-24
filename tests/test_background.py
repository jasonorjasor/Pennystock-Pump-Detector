"""A stock's past year and trading halts: joined correctly, never guessed, never stale."""
import sys
import tempfile
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock import background
from pennystock.calendar import sessions_between
from pennystock.lab import past
from pennystock.tracker import halts

DAY = pd.Timestamp("2026-12-23")
YEAR = sessions_between(DAY - background.KEPT, DAY)
RECENT = DAY - pd.Timedelta(days=140)


def bars(ticker, close, dates=YEAR, volume=1e6):
    close = np.asarray(close, float) * np.ones(len(dates))
    return pd.DataFrame({"ticker": ticker, "date": dates, "Open": close, "High": close * 1.02, "Low": close * .98, "Close": close,
                         "Volume": volume, "Stock Splits": 0.0})


class Provider:
    """Answers like Yahoo, and remembers what was asked."""
    def __init__(self, *stocks, broken=()):
        self.stocks, self.broken, self.asked = pd.concat(stocks, ignore_index=True), broken, []

    def recent(self, day=DAY):
        return self.stocks[self.stocks.date.between(day - pd.Timedelta(days=140), day)].reset_index(drop=True)

    def __call__(self, names, start, end):
        self.asked.append(list(names))
        found = self.stocks[self.stocks.ticker.isin(set(names) - set(self.broken)) & self.stocks.date.ge(start) & self.stocks.date.lt(end)]
        return found.reset_index(drop=True), []


def said(year, day=DAY):
    last = year[year.date <= day].groupby("ticker").date.max().rename("session").reset_index()
    return background.signs(last, year, day)


class YearTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name)

    def test_only_missing_stocks_are_downloaded_and_the_result_equals_a_full_download(self):
        rng = np.random.default_rng(5)
        walk = [bars(t, 3 * np.exp(np.cumsum(rng.normal(-.006, .08, len(YEAR))))) for t in "ABC"]
        yahoo = Provider(*walk)
        for day in YEAR[-6:-1]:
            background.update(yahoo.recent(day), day, self.folder, yahoo)
        self.assertEqual(yahoo.asked, [["A", "B", "C"]])
        yahoo.stocks = pd.concat([yahoo.stocks, bars("D", 2.0)], ignore_index=True)
        kept = background.update(yahoo.recent(), DAY, self.folder, yahoo)
        self.assertEqual(yahoo.asked[1:], [["D"]])
        order = ["ticker", "date"]
        pd.testing.assert_frame_equal(kept.sort_values(order, ignore_index=True), yahoo.stocks.sort_values(order, ignore_index=True), check_dtype=False)

    def test_a_split_since_yesterday_rescales_the_older_prices(self):
        before = Provider(bars("A", np.linspace(30, 2, len(YEAR))))
        background.update(before.recent(YEAR[-2]), YEAR[-2], self.folder, before)
        after = before.stocks.assign(Volume=before.stocks.Volume / 10, **{f: before.stocks[f] * 10 for f in ("Open", "High", "Low", "Close")})
        after.loc[after.index[-1], "Stock Splits"] = .1
        kept = background.update(Provider(after).recent(), DAY, self.folder, None)
        np.testing.assert_allclose(kept.Close, after.Close)
        np.testing.assert_allclose(kept.Volume, after.Volume)
        self.assertEqual(said(kept)["A"], {"lost_90": "Lost 92% of its value in a year"})

    def test_a_stock_without_its_year_is_left_out_and_never_called_new(self):
        yahoo = Provider(bars("A", 3.0), bars("LATE", 3.0), broken=["LATE"])
        self.assertEqual(said(background.update(yahoo.recent(), DAY, self.folder, yahoo)), {"A": {}})
        # It is asked for again on the next run, and answers.
        yahoo.broken = ()
        self.assertEqual(said(background.update(yahoo.recent(), DAY, self.folder, yahoo)), {"A": {}, "LATE": {}})
        self.assertEqual(yahoo.asked, [["A", "LATE"], ["LATE"]])

    def test_after_a_long_break_nothing_is_joined_across_the_gap(self):
        yahoo = Provider(bars("A", 3.0))
        background.update(yahoo.recent(YEAR[100]), YEAR[100], self.folder, yahoo)
        background.update(yahoo.recent(), DAY, self.folder, yahoo)
        self.assertEqual(yahoo.asked, [["A"], ["A"]])

    def test_a_stock_with_no_prices_today_keeps_its_year(self):
        yahoo = Provider(bars("A", 3.0), bars("B", 3.0))
        background.update(yahoo.recent(YEAR[-2]), YEAR[-2], self.folder, yahoo)
        only = yahoo.recent()
        kept = background.update(only[only.ticker == "A"], DAY, self.folder, yahoo)
        self.assertEqual((set(kept.ticker), len(yahoo.asked)), ({"A", "B"}, 1))

    def test_the_words_match_what_happened(self):
        spike = np.r_[np.full(150, 2.0), np.full(60, 5.0), np.full(len(YEAR) - 210, 1.0)]
        year = pd.concat([bars("NEW", 4.0, YEAR[-60:]), bars("SPIKE", spike), bars("GONE", np.geomspace(900, 1, len(YEAR))), bars("PLAIN", 3.0)], ignore_index=True)
        found = said(year)
        self.assertEqual(found["NEW"], {"new": f"Only started trading in {YEAR[-60]:%B %Y}"})
        self.assertEqual(found["SPIKE"], {"doubled_before": f"Already doubled within days once, in {YEAR[155]:%B %Y}, and is down 80% since"})
        self.assertEqual(found["GONE"], {"lost_90": "Lost more than 99% of its value in a year"})
        self.assertEqual(found["PLAIN"], {})
        spike[-30:] = .01
        self.assertIn("is down more than 99% since", said(bars("SPIKE", spike))["SPIKE"]["doubled_before"])

    def test_the_page_uses_exactly_the_signs_that_passed(self):
        self.assertEqual(set(background.SIGNS), {"lost_90", "new", "doubled_before"})
        self.assertLessEqual(set(background.SIGNS), set(past.SIGNS))
        self.assertGreater(len(YEAR), past.YEAR + past.MONTH)


def halt(ticker, day, reason, resumed=None, time="09:30:00"):
    return {"ticker": ticker, "day": day, "time": time, "reason": reason, "market": "NASDAQ", "resumed_day": resumed, "resumed_time": None}


class HaltTests(unittest.TestCase):
    def test_only_lasting_halts_without_an_end_count(self):
        rows = [halt("SEC", "2026-12-14", "H10"), halt("ASKED", "2026-10-14", "T12"), halt("BACK", "2026-12-14", "H10", resumed="2026-12-24"),
                halt("PAUSE", "2026-12-24", "LUDP"), halt("CHANGE", "2026-12-23", "M1"), halt("UNKNOWN", "2026-12-23", "ZZ")]
        self.assertEqual(halts.stopped(rows), {"ASKED": {"since": "2026-10-14", "why": halts.WHY["T12"]}, "SEC": {"since": "2026-12-14", "why": halts.WHY["H10"]}})

    def test_the_latest_halt_decides(self):
        ended = [halt("A", "2026-12-01", "T12"), halt("A", "2026-12-24", "LUDP", resumed="2026-12-24")]
        again = [halt("B", "2026-12-24", "T12", time="11:00:00"), halt("B", "2026-12-24", "LUDP", resumed="2026-12-24", time="09:40:00")]
        self.assertEqual(list(halts.stopped(ended[::-1] + again)), ["B"])

    def test_an_unreadable_list_is_unknown_and_not_empty(self):
        self.assertIsNone(halts.current(lambda: b"<html>busy"))
        for problem in (URLError("offline"), TimeoutError(), IncompleteRead(b"")):
            with patch.object(halts, "urlopen", side_effect=problem):
                self.assertIsNone(halts.current())
        self.assertEqual(halts.current(lambda: b"<rss><channel></channel></rss>"), {})

    def test_the_feed_is_read_as_nasdaq_writes_it(self):
        feed = """<rss xmlns:ndaq="http://www.nasdaqtrader.com/"><channel><item><ndaq:HaltDate>12/14/2026</ndaq:HaltDate><ndaq:HaltTime>07:00:00.000 </ndaq:HaltTime>
            <ndaq:IssueSymbol>MGN</ndaq:IssueSymbol><ndaq:Market>NASDAQ</ndaq:Market><ndaq:ReasonCode>H10</ndaq:ReasonCode><ndaq:ResumptionDate></ndaq:ResumptionDate>
            <ndaq:ResumptionTradeTime></ndaq:ResumptionTradeTime></item></channel></rss>"""
        self.assertEqual(halts.current(lambda: feed.encode()), {"MGN": {"since": "2026-12-14", "why": "the SEC suspended trading in it"}})


if __name__ == "__main__":
    unittest.main()
