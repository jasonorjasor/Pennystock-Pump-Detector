"""Age, past splits and insiders: each sign must use only what was known that day."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock.calendar import sessions_between
from pennystock.lab import past

GRID = sessions_between("2022-06-01", "2024-12-31")


def bars(ticker, close, start=0, splits=()):
    """One stock's daily bars. `splits` holds (position, factor)."""
    close = np.asarray(close, float)
    table = pd.DataFrame({"ticker": ticker, "date": GRID[start:start + len(close)], "Open": close, "High": close * 1.02, "Low": close * .98,
                          "Close": close, "Volume": 1e6, "Stock Splits": 0.0})
    for at, factor in splits:
        table.loc[at, "Stock Splits"] = factor
    return table


def filed(*rows):
    table = pd.DataFrame(rows, columns=["ticker", "form", "filed"])
    return table.assign(filed=pd.to_datetime(table.filed))


def signs(long, table, ticker="A"):
    days = pd.DataFrame({"session": GRID, "ticker": ticker})
    return past.attach(days, long, table).set_index("session")


OLD = filed(("A", "10-Q", "2022-05-31"), ("Z", "10-Q", "2022-05-31"))
OTHER = bars("Z", np.full(len(GRID), 3.0))


class SignTests(unittest.TestCase):
    def test_new_lasts_a_year_from_the_first_price_and_never_starts_at_the_edge_of_the_data(self):
        out = signs(pd.concat([bars("A", np.full(len(GRID) - 100, 3.0), start=100), OTHER]), OLD)
        self.assertEqual(list(np.flatnonzero(out.new.loc[GRID[100]:])), list(range(past.YEAR)))
        self.assertFalse(signs(pd.concat([bars("A", np.full(len(GRID), 3.0)), OTHER]), OLD).new.any())

    def test_a_foreign_company_is_known_from_the_session_after_its_first_form(self):
        table = filed(("A", "10-Q", "2022-05-31"), ("A", "6-K", str(GRID[120].date())))
        out = signs(pd.concat([bars("A", np.full(len(GRID) - 100, 3.0), start=100), OTHER]), table)
        self.assertEqual((out.new_foreign.idxmax(), int(out.new_foreign.sum())), (GRID[121], past.YEAR - 21))

    def test_two_reverse_splits_count_from_the_day_of_the_second(self):
        out = signs(pd.concat([bars("A", np.full(len(GRID), 3.0), splits=[(50, .1), (200, .05), (300, 2.0)]), OTHER]), OLD)
        self.assertEqual(list(np.flatnonzero(out.merged_twice)), list(range(200, 550)))

    def test_a_long_collapse_needs_a_full_year_of_prices(self):
        close = np.r_[np.full(300, 40.0), np.geomspace(40, 3.9, 100), np.full(len(GRID) - 400, 3.9)]
        out = signs(pd.concat([bars("A", close), OTHER]), OLD)
        expected = [day for day in range(past.YEAR, len(GRID)) if close[day] <= .1 * close[day - past.YEAR]]
        self.assertEqual(list(np.flatnonzero(out.lost_90)), expected)
        self.assertGreater(len(expected), 100)

    def test_an_old_doubling_counts_after_a_month_and_for_a_year(self):
        close = np.r_[np.full(100, 1.0), np.full(len(GRID) - 100, 2.5)]
        found = np.flatnonzero(signs(pd.concat([bars("A", close), OTHER]), OLD).doubled_before)
        # The rise is seen on days 100 to 105, from 21 sessions later until 250 sessions after the last.
        self.assertEqual((found[0], found[-1]), (121, 105 + past.YEAR))

    def test_under_a_dollar_uses_the_price_on_the_tape_not_the_adjusted_one(self):
        # A later 1-for-10 split makes $0.80 look like $8.
        close = np.full(len(GRID), 8.0)
        found = np.flatnonzero(signs(pd.concat([bars("A", close, splits=[(200, .1)]), OTHER]), OLD).under_dollar)
        self.assertEqual((found[0], found[-1]), (past.RECENT - 1, 199))

    def test_an_insider_notice_counts_for_thirty_sessions_from_the_next_one(self):
        table = filed(("A", "10-Q", "2022-05-31"), ("A", "144", str(GRID[40].date())))
        out = signs(pd.concat([bars("A", np.full(len(GRID), 3.0)), OTHER]), table)
        self.assertEqual(list(np.flatnonzero(out.insiders)), list(range(41, 71)))

    def test_later_prices_and_filings_never_change_earlier_days(self):
        rng = np.random.default_rng(3)
        close = np.exp(np.cumsum(rng.normal(-.012, .12, len(GRID)))) * 40
        close[100:] *= 3
        long = pd.concat([bars("A", close, splits=[(150, .2), (300, .1)]), OTHER])
        table = filed(("A", "10-Q", "2022-05-31"), ("A", "144", "2023-01-05"), ("A", "6-K", "2023-05-01"), ("A", "144", "2024-05-01"))
        cut = GRID[400]
        everything = signs(long, table).loc[:cut, [s for s in past.SIGNS if s != "under_dollar"]]
        days = pd.DataFrame({"session": GRID[GRID <= cut], "ticker": "A"})
        earlier = past.attach(days, long[long.date <= cut], table[table.filed <= cut]).set_index("session")[everything.columns]
        pd.testing.assert_frame_equal(everything, earlier, check_freq=False)
        self.assertTrue(everything.any().sum() >= 3)


if __name__ == "__main__":
    unittest.main()
