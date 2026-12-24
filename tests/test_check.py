"""One stock looked up: the live test's own estimate, honest limits, and never a promise of safety."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pennystock import check, cli
from pennystock.lab import events, forward
from test_forward import CUT, DAY, close_of
from test_lab import SESSIONS, history

LISTED = {f"T{k:02d}": {"issuer": f"Company {k} Common Stock", "listing_deficiency": False} for k in range(40)}


class CheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.root = Path(root.name)
        cls.long = pd.concat([history(f"T{k:02d}", k, len(SESSIONS), .05) for k in range(40)], ignore_index=True)
        events.panel(cls.long[cls.long.date <= SESSIONS[CUT]])[0].to_parquet(cls.root / "panel.parquet")
        forward.freeze(cls.root / "frozen", cls.root)
        cls.model = forward.load(cls.root / "frozen")

    def look(self, ticker="T01", at=DAY, bars=None, model=True, listed=LISTED, filed=None):
        bars = self.long if bars is None else bars

        def fetch(symbols, start, end, sleep=None):
            return bars[bars.ticker.isin(symbols) & bars.date.ge(start) & bars.date.lt(end)].reset_index(drop=True), []
        return check.check(ticker, self.model if model else None, listed, now=close_of(at), fetch=fetch, filed=filed)

    def calm(self, **last):
        """A quiet $2 stock, with changes to its last day."""
        dates = SESSIONS[DAY - 80:DAY + 1]
        close = 2 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, .01, len(dates))))
        bars = pd.DataFrame({"ticker": "T01", "date": dates, "Open": close, "High": close * 1.01, "Low": close * .99, "Close": close,
                             "Volume": 1e6 * (1 + .1 * np.sin(np.arange(len(dates)))), "Stock Splits": 0.0})
        for field, factor in last.items():
            columns = ["High", "Close"] if field == "price" else ["Volume"]
            bars.loc[bars.index[-1], columns] *= factor
        return bars

    def test_the_estimate_is_the_one_the_live_test_would_log(self):
        panel, _ = events.panel(self.long[self.long.date <= SESSIONS[DAY]])
        expected = forward._rank_columns(panel[panel.session == SESSIONS[DAY]], self.model).set_index("ticker").boosted
        self.assertGreater(len(expected), 10)
        for ticker in expected.index[:12]:
            found = self.look(ticker.lower() if ticker > "T05" else f" ${ticker} ")
            self.assertEqual((found["state"], found["company"]), ("checked", LISTED[ticker]["issuer"]))
            self.assertAlmostEqual(found["estimate"], expected[ticker], places=9)
            bin_ = sum(expected[ticker] >= edge for edge in check.ESTIMATES[1:-1])
            self.assertEqual(found["similar"], check.reference()["estimates"][bin_])

    def test_only_the_highest_step_of_each_sign_is_named(self):
        quiet = self.look(bars=self.calm(), model=False)
        self.assertEqual((quiet["level"], quiet["signs"]), ("No warning signs found", []))
        self.assertIn("does not mean safe", check.text(quiet))
        found = self.look(bars=self.calm(price=1.6, volume=12), model=False)
        signs = {s["sign"]: s for s in found["signs"]}
        self.assertEqual(set(signs), {"run_up", "jump", "volume"})
        past = check.reference()["signs"]
        self.assertEqual((signs["run_up"]["fell"], signs["volume"]["fell"]), (past["run_up"][1]["fell"], past["volume"][1]["fell"]))
        self.assertRegex(signs["jump"]["text"], r"Jumped (59|60|61|62)% in one day")
        self.assertEqual([s["fell"] for s in found["signs"]], sorted((s["fell"] for s in found["signs"]), reverse=True))
        self.assertEqual(found["level"], "Very high risk")

    def test_a_listing_problem_is_never_called_no_warning_signs(self):
        flagged = {"T01": {"issuer": "Company", "listing_deficiency": True}}
        with patch.object(forward, "_rank_columns", return_value=pd.DataFrame({"boosted": [.05]}, index=["T01"])):
            found, clean = (self.look(bars=self.calm(), listed=x) for x in (flagged, LISTED))
        self.assertEqual((found["level"], [s["sign"] for s in found["signs"]]), ("Some warning signs", ["listing"]))
        self.assertEqual(clean["level"], "No warning signs found")

    def test_a_filing_brings_its_own_past_counts_and_never_lowers_the_rating(self):
        past = check.reference()
        filed = {"through": "2025-09-25", "stocks": {"T01": {"cik": 7, "registered": "2025-09-02"}}}
        for at, estimate in enumerate((.05, .15, .25, .35, .45, .55, .65, .75)):
            with patch.object(forward, "_rank_columns", return_value=pd.DataFrame({"boosted": [estimate]}, index=["T01"])):
                found, plain = (self.look(bars=self.calm(), filed=x) for x in (filed, None))
            self.assertEqual((found["estimate"], found["similar"]), (estimate, past["filings"]["estimates"][at]))
            self.assertGreater(found["similar"]["fell"], plain["similar"]["fell"])
            order = [words for _, words in check.LEVELS][::-1]
            order.insert(1, "Some warning signs")
            self.assertGreater(order.index(found["level"]) + (estimate >= .2), order.index(plain["level"]))
            self.assertIn("had a filing like this", check.message(found))
        self.assertEqual([s["text"] for s in found["signs"]], ["Filed to put more shares up for sale (September 2)"])

    def test_a_filing_is_compared_with_calm_stocks_only_when_the_price_is_calm(self):
        past = check.reference()["filings"]
        filed = {"through": "2025-09-25", "stocks": {"T01": {"cik": 7, "late": "2025-09-02"}}}
        calm = self.look(bars=self.calm(), filed=filed)["signs"][0]
        wild = next(s for s in self.look(bars=self.calm(price=1.6), filed=filed)["signs"] if s["sign"] == "late")
        self.assertEqual((calm["fell"], calm["others_fell"]), (past["signs"]["late"]["calm"]["fell"], past["calm"]["fell"]))
        self.assertEqual(wild["fell"], past["signs"]["late"]["with_price_signs"]["fell"])
        self.assertNotIn("others_fell", wild)

    def test_only_a_reverse_split_inside_the_chart_marks_its_prices_as_adjusted(self):
        for back, ratio, expected in ((10, .1, True), (63, .1, True), (64, .1, False), (70, .1, False), (10, 3, False)):
            bars = self.calm()
            bars.loc[bars.index[-1 - back], "Stock Splits"] = ratio
            self.assertEqual(self.look(bars=bars)["merged"], expected, (back, ratio))
        self.assertFalse(self.look(bars=self.calm())["merged"])

    def test_unchecked_filings_are_said_plainly(self):
        filed = {"through": "2025-09-25", "stocks": {"T01": {"cik": 7}}}
        self.assertNotIn("not checked", check.text(self.look(bars=self.calm(), filed=filed)))
        for missing in (None, filed | {"stocks": {}}):
            self.assertIn("SEC filings were not checked", check.text(self.look(bars=self.calm(), filed=missing)))

    def test_stocks_outside_the_tested_range_get_no_rating(self):
        dear, thin = self.calm(price=1.6), self.calm(price=1.6)
        dear[events.PRICES] *= 10
        thin["Volume"] /= 1000
        for bars, listed, reason in ((dear, LISTED, "price"), (thin, LISTED, "volume"), (self.calm(price=1.6), {"ZZZ": {}}, "listing")):
            found = self.look(bars=bars, listed=listed)
            self.assertEqual((found["state"], found["reason"], found["similar"]), ("not_covered", reason, None))
            self.assertNotIn("level", found)
            self.assertIn("Jumped", check.text(found))
            self.assertNotIn("Fell sharply after", check.text(found))
        self.assertEqual(self.look(bars=self.calm(), listed={})["state"], "checked")  # No listings on this computer.

    def test_missing_old_and_short_prices_are_said_plainly(self):
        bars = self.calm()
        self.assertEqual(self.look("NOPE")["state"], "no_prices")
        self.assertEqual(self.look(bars=bars.tail(15))["state"], "too_little_history")
        gap = self.look(bars=bars.iloc[:-1])
        self.assertEqual((gap["state"], gap["session"], gap["missing"]), ("checked", str(SESSIONS[DAY - 1].date()), [str(SESSIONS[DAY].date())]))
        self.assertIn("No complete prices yet", check.text(gap))
        self.assertEqual(self.look(bars=bars.iloc[:-6])["state"], "old_prices")
        for wrong in ("", "not a ticker", "../x"):
            with self.assertRaises(ValueError):
                self.look(wrong)

    def test_the_stored_rates_are_complete_and_rise_with_the_estimate(self):
        past = check.reference()
        self.assertEqual(sum(b["days"] for b in past["estimates"]), past["all"]["days"])
        fell = [b["fell"] for b in past["estimates"]]
        self.assertEqual(fell, sorted(fell))
        for name, (_, edges, _) in check.SIGNS.items():
            rates = [s["fell"] for s in past["signs"][name]]
            self.assertEqual((len(rates), rates), (len(edges), sorted(rates)))
            self.assertGreater(rates[0], past["all"]["fell"] * 1.3)

    def test_the_command_prints_plain_text(self):
        with patch.object(check, "look_up", return_value=self.look(bars=self.calm(), model=False)), patch("builtins.print") as shown:
            self.assertEqual(cli.main(["check", "T01"]), 0)
        self.assertIn("NO WARNING SIGNS FOUND", shown.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
