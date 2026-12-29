"""Rules that must hold for any prices, tried on thousands of made-up histories by Hypothesis.

When one breaks, Hypothesis shrinks the history to the smallest that still breaks it and prints that.
"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

try:
    from hypothesis import HealthCheck, given, settings
    from hypothesis import strategies as st
except ImportError:
    raise unittest.SkipTest("These tests need Hypothesis: pip install hypothesis") from None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock import check, page, reports
from pennystock.calendar import sessions_between
from pennystock.lab import events

SESSIONS = sessions_between("2025-01-02", "2025-06-30")
FIELDS = ["Open", "High", "Low", "Close"]
# The same examples on every run, so a failure on GitHub can be repeated at home.
thorough = settings(max_examples=80, deadline=None, derandomize=True, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])


@st.composite
def histories(draw, splits=True, holes=True, shortest=1):
    """One to three stocks with wild moves, days without trades, missing days, and splits recorded or not."""
    frames = []
    for number in range(draw(st.integers(1, 3))):
        length = draw(st.integers(shortest, 80))
        rng = np.random.default_rng(draw(st.integers(0, 2**32 - 1)))
        close = draw(st.sampled_from([.0003, .4, 3, 40])) * np.exp(np.cumsum(rng.normal(0, draw(st.sampled_from([0, .02, .3])), length)))
        opened = close * np.exp(rng.normal(0, .02, length))
        frame = pd.DataFrame({"ticker": f"T{number}", "date": SESSIONS[-length:], "Open": opened, "High": np.maximum(opened, close) * 1.01, "Low": np.minimum(opened, close) * .99,
                              "Close": close, "Volume": rng.integers(1, draw(st.sampled_from([10, 5_000_000])), length).astype(float), "Stock Splits": 0.})
        days = st.integers(0, length - 1)
        if splits:
            for at in draw(st.lists(days, max_size=3)):
                ratio = draw(st.sampled_from([1 / 250, 1 / 20, .5, 2, 10]))
                # Recorded and handled, recorded but missed in the prices, or not recorded at all.
                kind = draw(st.sampled_from(["handled", "missed", "unrecorded"]))
                if kind != "unrecorded":
                    frame.loc[at, "Stock Splits"] = ratio
                if kind != "handled":
                    frame.loc[at:, FIELDS] /= ratio
        if holes:
            for at in draw(st.lists(days, max_size=4)):
                field, value = draw(st.sampled_from([("Volume", 0.), ("Volume", np.nan), ("High", 0.), ("Open", np.nan), ("Close", 1e-9)]))
                frame.loc[at, field] = value
            frame = frame.drop(index=draw(st.sets(days, max_size=length // 2)))
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


class OddDataTests(unittest.TestCase):
    def setUp(self):
        self.reached = 0

    def tearDown(self):
        # A rule that is hardly ever reached would pass without testing anything.
        self.assertGreater(self.reached, 25, "too few examples got as far as the rule")

    @settings(thorough, max_examples=400)
    @given(histories())
    def test_repairing_keeps_every_day_and_what_was_traded(self, bars):
        fixed, counts = events.repair(bars)
        self.reached += counts["breaks"] > 0
        self.assertEqual(len(fixed), len(bars))
        self.assertEqual(fixed.ticker.str.split("~").str[0].tolist(), bars.ticker.tolist())
        self.assertFalse(fixed.duplicated(["ticker", "date"]).any())
        # Rescaling moves price and volume opposite ways, so the money traded stays the same.
        np.testing.assert_allclose(fixed.Close * fixed.Volume, bars.Close * bars.Volume, rtol=1e-9)
        self.assertEqual(counts["breaks"], counts["rescaled"] + counts["cut"])

    @thorough
    @given(histories(splits=False, holes=False, shortest=45), st.integers(1, 20))
    def test_later_days_never_change_what_was_known_earlier(self, bars, back):
        day = SESSIONS[-back]
        early = bars[bars.date <= day]
        known = ["session", "ticker", "price", "dollar_volume", "score", "return", "vol_ratio", "prior_volatility", "return_5d", "return_20d", "alert"]
        # Made-up jumps may look like missed splits, and repairing those rewrites the past on purpose.
        if any(events.repair(b)[1]["breaks"] for b in (bars, early)):
            return
        rows, then = (events.panel(b, max_price=np.inf, min_dollar_volume=0)[0] for b in (bars, early))
        self.reached += len(then) > 0
        pd.testing.assert_frame_equal(rows.loc[rows.session <= day, known].reset_index(drop=True), then[known].reset_index(drop=True))

    @thorough
    @given(histories(), st.booleans())
    def test_the_stock_check_always_gives_a_plain_answer(self, bars, listed):
        names = {t: {"issuer": f"{t} Inc.", "listing_deficiency": False} for t in ("T0", "T1", "T9")} if listed else None
        found = check.check_many(["T0", "T1", "T2", "T9"], bars, None, names, pd.Timestamp("2025-06-30 23:00", tz="UTC"), year=bars)
        self.assertEqual(found["T9"]["state"], "no_prices")
        for ticker, result in found.items():
            shown = json.dumps(page._slim(result), allow_nan=False)
            self.assertNotRegex(shown + check.text(result), r"\bnan\b|\binf\b|None|NaT")
            self.assertIn(ticker, check.text(result))
            self.reached += result["state"] in ("checked", "not_covered")
            self.assertEqual(result["state"] == "checked", "level" in result)
            for sign in result["signs"]:
                # Only a stock that is normally quiet may have a sign without a number.
                self.assertTrue("fell" in sign or result.get("sudden"))
                self.assertTrue(0 <= sign.get("fell", 0) <= 1)
            if result["signs"] and result["state"] == "checked":
                self.assertNotEqual(result["level"], "No warning signs found")

    @thorough
    @given(st.floats(0, 5.999), st.floats(1.5, 1e9))
    def test_report_words_never_overstate(self, months, growth):
        row = pd.Series({"months": months, "growth": growth, "period": pd.Timestamp("2026-06-30")})
        said = reports._words("more_shares", row)
        self.reached += 1
        number = 10 if "more than 10" in said else float(said.split()[1])
        self.assertLessEqual(number, growth + 1e-6)
        self.assertRegex(reports._words("cash_short", row), r"^Had cash for (less than a month|about a month|about [2-6] months) at")


if __name__ == "__main__":
    unittest.main()
