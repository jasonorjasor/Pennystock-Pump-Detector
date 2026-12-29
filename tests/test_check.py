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
from pennystock.calendar import sessions_between
from pennystock.lab import events, forward, higher, sudden
from test_forward import CUT, DAY, close_of
from test_lab import SESSIONS, history

LISTED = {f"T{k:02d}": {"issuer": f"Company {k} Common Stock", "listing_deficiency": False} for k in range(40)}


class Always:
    """A model that gives every stock the same estimate."""
    def __init__(self, estimate):
        self.estimate = estimate

    def predict_proba(self, rows):
        return np.tile([1 - self.estimate, self.estimate], (len(rows), 1))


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

    def look(self, ticker="T01", at=DAY, bars=None, model=True, listed=LISTED, filed=None, reported=None):
        bars = self.long if bars is None else bars

        def fetch(symbols, start, end, sleep=None):
            return bars[bars.ticker.isin(symbols) & bars.date.ge(start) & bars.date.lt(end)].reset_index(drop=True), []
        return check.check(ticker, self.model if model else None, listed, now=close_of(at), fetch=fetch, filed=filed, reported=reported)

    def calm(self, **last):
        """A quiet $2 stock that has traded for years, with changes to its last day."""
        dates = sessions_between(SESSIONS[DAY] - pd.Timedelta(days=500), SESSIONS[DAY])
        moves = np.random.default_rng(1).normal(0, .01, 81)
        close = 2 * np.exp(np.r_[.01 * np.sin(np.arange(len(dates) - 81)), np.cumsum(moves)])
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

    def priced(self, price, second="own", start=None, swings=1.5):
        """The quiet stock at another price, optionally first traded on `start`, with a filing on record."""
        bars = self.calm()
        fields = ["Open", "High", "Low", "Close"]
        middle = bars.Close.iloc[-81:].mean()
        shape = (bars[fields] / middle) ** swings
        bars[fields] = shape / shape.Close.iloc[-1] * price
        if start is not None:
            bars = bars.iloc[start:].reset_index(drop=True)
        filed = {"through": str(SESSIONS[DAY].date()), "stocks": {"T01": {"cik": 7, "registered": str(SESSIONS[DAY - 3].date())}}}
        artifact = self.model | {"models": {"boosted": Always(.15)}} if second == "own" else second
        return check.check_many(["T01"], bars[bars.date >= SESSIONS[DAY] - forward.HISTORY].reset_index(drop=True), self.model, LISTED, close_of(DAY), filed, bars, None, artifact)["T01"]

    def test_each_price_range_uses_its_own_model_and_counts(self):
        dear, cheap = check.reference(higher.REFERENCE), check.reference()
        found = self.priced(8)
        self.assertEqual((found["state"], found["estimate"], found["similar"]), ("checked", .15, dear["estimates"][1]))
        self.assertEqual(found["usual"], dear["all"]["fell"])
        self.assertIn("stocks from $5 to $20 overall", check.message(found))
        # A filing was only tested at $5 or less.
        self.assertEqual(found["signs"], [])
        low = self.priced(4)
        self.assertNotEqual(low["estimate"], .15)
        self.assertNotIn("dear", low)
        self.assertEqual((low["usual"], [s["sign"] for s in low["signs"]]), (cheap["all"]["fell"], ["registered"]))
        self.assertEqual((self.priced(5)["usual"], self.priced(20)["usual"]), (cheap["all"]["fell"], dear["all"]["fell"]))
        self.assertEqual([self.priced(p).get("reason") for p in (20, 21)], [None, "price"])

    def woken(self, price=2, today=400, jump=1.0, first=.05, second=.05, listed=LISTED, at=DAY):
        """A stock that trades about $20,000 a day, then much more on its last day, perhaps with a jump."""
        bars = self.calm()
        fields, last = ["Open", "High", "Low", "Close"], bars.index[-1]
        # Wide enough swings to be part of the test above $5 too.
        shape = (bars[fields] / bars.Close.iloc[-81:].mean()) ** 1.5
        bars[fields] = shape / shape.Close.iloc[-1] * price
        bars["Volume"] *= .01 * 2 / price
        bars.loc[last, "Volume"] *= today
        bars.loc[last, ["High", "Close"]] *= jump
        filed = {"through": str(SESSIONS[DAY].date()), "stocks": {"T01": {"cik": 7, "registered": str(SESSIONS[DAY - 3].date())}}}
        low, dear = (self.model | {"models": {"boosted": Always(p)}} for p in (first, second))
        return check.check_many(["T01"], bars[bars.date >= SESSIONS[DAY] - forward.HISTORY].reset_index(drop=True), low, listed, close_of(at), filed, bars, None, dear)["T01"]

    def test_a_quiet_stock_is_rated_only_on_a_day_it_gets_busy(self):
        busy, thin = check.reference(sudden.REFERENCE), self.woken(today=1)
        self.assertEqual((thin["state"], thin["reason"], "sudden" in thin), ("not_covered", "volume", False))
        for price, kind in ((2, "low"), (8, "dear")):
            found = self.woken(price, first=.35, second=.35)
            self.assertEqual((found["state"], found["sudden"], found["similar"], found["usual"]), ("checked", True, busy[kind]["estimates"][3], busy[kind]["all"]["fell"]))
            self.assertIn("suddenly got busy", check.message(found))
        # Above $20 nothing was tested.
        self.assertEqual(self.woken(25)["reason"], "price")

    def test_a_busy_day_that_cannot_be_rated_keeps_nothing_from_the_busy_counts(self):
        """Or the check on the public page would stop the daily update."""
        usual = check.reference()
        for found in (self.woken(jump=2.0, listed={"ZZZ": {}}), self.woken(jump=2.0, at=DAY + 9)):
            self.assertNotEqual(found["state"], "checked")
            self.assertNotIn("sudden", found)
            self.assertEqual(found["usual"], usual["all"]["fell"])
            self.assertLessEqual({s["fell"] for s in found["signs"] if s["sign"] == "jump"}, {usual["signs"]["jump"][0]["fell"]})

    def test_a_jump_never_comes_with_a_calm_number(self):
        """XHG rose 147% on 2026-12-09, the model said 8%, and it fell 63% the next day."""
        busy = check.reference(sudden.REFERENCE)
        for price, kind in ((2, "low"), (4, "dear")):
            found = self.woken(price, jump=2.0)
            self.assertEqual((found["similar"], found["jumped"], found["level"]), (busy[kind]["jumped"][0], True, "High risk"))
            self.assertNotIn("jumped", self.woken(price))

    def test_signs_not_tested_on_such_days_are_named_without_a_rate(self):
        found = self.woken(jump=2.0)
        rates = {s["sign"]: s.get("fell") for s in found["signs"]}
        self.assertIsNone(rates["registered"])
        self.assertEqual(rates["jump"], check.reference(sudden.REFERENCE)["low"]["signs"]["jump"][0]["fell"])
        self.assertIn("  - Filed to put more shares up for sale (", check.text(found))

    def test_a_loss_is_never_rounded_to_everything(self):
        self.assertEqual([check.SIGNS["crash"][2](v) for v in (.9995, .94)], ["Lost more than 99% of its value in about a month", "Lost 94% of its value in about a month"])

    def test_a_new_stock_above_five_dollars_always_comes_with_the_caution(self):
        found = self.priced(8, start=-120)
        self.assertEqual(([s["sign"] for s in found["signs"]], found["caution"], found["level"]), (["new"], check.CAUTION, "Some warning signs"))
        self.assertIn(check.CAUTION, check.text(found))
        self.assertNotIn("caution", self.priced(8))

    def test_a_stock_that_barely_moves_gets_no_rating_above_five_dollars(self):
        found = self.priced(10, swings=.2)
        self.assertEqual((found["state"], found["reason"]), ("not_covered", "still"))
        self.assertEqual(self.priced(4, swings=.2)["state"], "checked")

    def test_without_the_second_model_the_strongest_sign_decides(self):
        found = self.priced(8, second=None, start=-120)
        self.assertNotIn("estimate", found)
        self.assertEqual(found["level"], "Some warning signs")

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
            own, overall = past["background"]["estimates"][0][at], past["estimates"][at]
            adds = own["fell"] > overall["fell"]
            self.assertEqual((found["estimate"], found["similar"], plain["similar"]), (estimate, own if adds else overall, overall))
            self.assertEqual(found.get("similar_past"), 1 if adds else None)
            # Where the price looks calm, the past is worth the most.
            self.assertTrue(adds or at > 2)
            order = [words for _, words in check.LEVELS][::-1]
            order.insert(1, "Some warning signs")
            self.assertGreater(order.index(found["level"]) + (estimate >= .2), order.index(plain["level"]))
            self.assertEqual("had a warning in their past or filings" in check.message(found), adds)
        self.assertEqual([s["text"] for s in found["signs"]], ["Filed to put more shares up for sale (September 2)"])

    def test_a_filing_is_compared_with_calm_stocks_only_when_the_price_is_calm(self):
        past = check.reference()["background"]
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

    def test_two_warnings_from_the_past_are_counted_together_and_two_filings_once(self):
        past = check.reference()["background"]
        both = {"through": "2025-09-25", "stocks": {"T01": {"cik": 7, "registered": "2025-09-02", "late": "2025-09-03"}}}
        for words, filed, held in (({}, both, 1), ({"new": "New"}, None, 1), ({"new": "New"}, both, 2), ({"new": "New", "lost_90": "Lost", "doubled_before": "Did"}, both, 2)):
            with patch.object(check.background, "signs", return_value={"T01": words}), \
                    patch.object(forward, "_rank_columns", return_value=pd.DataFrame({"boosted": [.25]}, index=["T01"])):
                found = self.look(bars=self.calm(), filed=filed)
            self.assertEqual((found["similar_past"], found["similar"]), (held, past["estimates"][held - 1][2]))
            self.assertEqual({s["sign"]: s["fell"] for s in found["signs"]},
                             {name: past["signs"][name]["calm"]["fell"] for name in (*words, *(("registered", "late") if filed else ()))})
        with patch.object(check.background, "signs", return_value={}):
            found = self.look(bars=self.calm())
        self.assertNotIn("similar_past", found)
        self.assertIn("past year was not checked", check.text(found))

    def test_low_cash_or_new_shares_raise_the_rating_only_together(self):
        past = check.reference()
        for signs, held in ((["cash_short"], 0), (["more_shares"], 0), (["cash_short", "more_shares"], 1)):
            reported = {"through": "2025-06-30", "stocks": {"T01": dict.fromkeys(signs, "Words")}}
            with patch.object(forward, "_rank_columns", return_value=pd.DataFrame({"boosted": [.05]}, index=["T01"])):
                found = self.look(bars=self.calm(), reported=reported)
            self.assertEqual(found.get("similar_past", 0), held)
            self.assertEqual(found["similar"], past["background"]["estimates"][0][0] if held else past["estimates"][0])
            self.assertEqual(({s["sign"] for s in found["signs"]}, found["level"], found["reported"]), (set(signs), "Some warning signs", True))
            self.assertEqual({s["fell"] for s in found["signs"]}, {past["background"]["signs"][n]["calm"]["fell"] for n in signs})
        self.assertIn("No recent numbers for its cash", check.text(self.look(bars=self.calm())))

    def test_a_recent_listing_is_named_with_its_month_and_its_own_record(self):
        bars = self.calm()
        found = self.look(bars=bars[bars.date >= SESSIONS[DAY - 80]], model=False)
        self.assertEqual([(s["sign"], s["text"]) for s in found["signs"]], [("new", f"Only started trading in {SESSIONS[DAY - 80]:%B %Y}")])
        self.assertEqual(found["signs"][0]["fell"], check.reference()["background"]["signs"]["new"]["calm"]["fell"])
        self.assertNotIn("not checked", check.text(found).replace("Its SEC filings were not checked.", ""))

    def test_a_warning_from_the_past_raises_the_risk_of_calm_stocks_step_by_step(self):
        past = check.reference()
        for at in range(5):
            none, one, two = past["estimates"][at], *(row[at] for row in past["background"]["estimates"])
            if at < 3:
                self.assertLess(none["fell"], one["fell"])
            self.assertLess(one["fell"], two["fell"])
        for name, rates in past["background"]["signs"].items():
            self.assertGreater(rates["calm"]["fell"], 1.3 * past["background"]["calm"]["fell"], name)

    def test_a_stop_in_trading_comes_first(self):
        found = self.look(bars=self.calm()) | {"halt": {"since": "2025-09-02", "why": "the SEC suspended trading in it", "checked": "2025-09-26"}}
        self.assertTrue(check.text(found).splitlines()[1].startswith("TRADING IS STOPPED. On 2025-09-02, the SEC suspended trading in it."))
        self.assertIn("still true on 2025-09-26", check.text(found))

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
