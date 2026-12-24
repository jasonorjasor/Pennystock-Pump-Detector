"""A company's own numbers: read from the right line, known only after filing, and never guessed."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock.lab import statements

COLUMNS = ["adsh", "tag", "version", "ddate", "qtrs", "uom", "segments", "coreg", "value", "footnote"]


def number(adsh, tag, value, ddate=20240331, qtrs=0, uom="USD", segments=None, coreg=None):
    return [adsh, tag, "us-gaap/2024", ddate, qtrs, uom, segments, coreg, value, None]


def quarter(folder, reports, numbers, name="2024Q2"):
    path = Path(folder) / f"{name}.zip"
    sub = pd.DataFrame([r if len(r) == 5 else (*r, "10-Q") for r in reports], columns=["adsh", "cik", "period", "filed", "form"])
    with zipfile.ZipFile(path, "w") as files:
        files.writestr("sub.txt", sub.assign(name="X").to_csv(sep="\t", index=False))
        files.writestr("num.txt", pd.DataFrame(numbers, columns=COLUMNS).to_csv(sep="\t", index=False))
    return path


class StatementTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name)

    def table(self, reports, numbers, ciks=range(100)):
        return statements.reports(statements.read(quarter(self.folder, reports, numbers), set(ciks)))

    def one(self, *numbers):
        return self.table([("a", 1, 20240331, 20240510)], numbers).iloc[0]

    def test_months_of_cash(self):
        cash, spent = number("a", "CashAndCashEquivalentsAtCarryingValue", 900), number("a", "NetCashProvidedByUsedInOperatingActivities", -600, qtrs=1)
        self.assertEqual(self.one(cash, spent).months, 4.5)
        # Nine months of spending is spread over nine months, and the longest stretch is used.
        self.assertEqual(self.one(cash, number("a", spent[1], -900, qtrs=3), spent).months, 9)
        self.assertEqual(self.one(cash, spent, number("a", "ShortTermInvestments", 300)).months, 6)
        self.assertEqual(self.one(cash, number("a", spent[1], 50, qtrs=1)).months, np.inf)
        self.assertTrue(np.isnan(self.one(cash).months))
        self.assertTrue(np.isnan(self.one(spent).months))
        # Last year's numbers, one part of a company, and another currency are not this company's position.
        for other in (number("a", spent[1], -600, qtrs=1, ddate=20230331), number("a", spent[1], -600, qtrs=1, segments="Parent=X;"),
                      number("a", spent[1], -600, qtrs=1, coreg="SUB"), number("a", spent[1], -600, qtrs=1, uom="CNY")):
            self.assertTrue(np.isnan(self.one(cash, other).months), other)

    def test_sales_need_an_income_statement_and_any_sale_counts(self):
        lost = number("a", "NetIncomeLoss", -5, qtrs=1)
        self.assertIs(self.one(number("a", "StockholdersEquity", -7)).sales, pd.NA)
        self.assertFalse(self.one(lost).sales)
        self.assertFalse(self.one(lost, number("a", "Revenues", 0, qtrs=1), number("a", "CostOfRevenue", 3, qtrs=1), number("a", "DeferredRevenueCurrent", 9),
                                  number("a", "IncreaseDecreaseInDeferredRevenue", 9, qtrs=1)).sales)
        for tag in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "GrantRevenue", "SalesRevenueNet", "Revenue", "InterestAndDividendIncomeOperating"):
            self.assertTrue(self.one(lost, number("a", tag, 2, qtrs=1)).sales, tag)
        self.assertTrue(self.one(lost, number("a", "Revenues", 2, qtrs=1, segments="ProductOrService=X;")).sales)

    def test_share_classes_are_added_up_but_a_total_wins(self):
        a, b = (number("a", "EntityCommonStockSharesOutstanding", v, uom="shares", ddate=20240430, segments=f"ClassOfStock={c};") for v, c in ((70, "A"), (30, "B")))
        self.assertEqual(self.one(a, b).shares, 100)
        self.assertEqual(self.one(a, b, number("a", "EntityCommonStockSharesOutstanding", 105, uom="shares", ddate=20240430)).shares, 105)
        self.assertEqual(self.one(a, number("a", "EntityCommonStockSharesOutstanding", 9, uom="shares", ddate=20230430)).shares, 70)

    def test_only_known_companies_are_read(self):
        numbers = [number("a", "StockholdersEquity", -7), number("b", "StockholdersEquity", 8)]
        table = self.table([("a", 1, 20240331, 20240510), ("b", 2, 20240331, 20240511)], numbers, ciks=[2])
        self.assertEqual((table.cik.tolist(), table.owned.tolist()), ([2], [8]))

    def counts(self, *rows):
        return pd.DataFrame([{"cik": 1, "filed": pd.Timestamp(f), "period": pd.Timestamp(f) - pd.Timedelta(days=40), "shares": s, "months": np.nan, "owned": np.nan, "sales": pd.NA}
                             for f, s in rows]).astype({"sales": "boolean"})

    def test_growth_is_against_a_year_before_with_splits_taken_out(self):
        table = self.counts(("2023-05-10", 100), ("2023-08-10", 110), ("2024-05-12", 160), ("2024-08-10", 30))
        none = pd.DataFrame({"cik": [], "date": pd.to_datetime([]), "ratio": []}).astype({"cik": "int64"})
        np.testing.assert_allclose(statements.growth(table, none), [np.nan, np.nan, 1.6, 30 / 110])
        merged = pd.DataFrame({"cik": [1, 2, 1], "date": pd.to_datetime(["2024-06-20", "2024-06-20", "2023-01-05"]), "ratio": [.1, .5, .1]})
        np.testing.assert_allclose(statements.growth(table, merged), [np.nan, np.nan, 1.6, 30 / 11])
        found = statements.flags(table, merged)
        self.assertEqual(found.more_shares.tolist(), [pd.NA, pd.NA, True, True])
        self.assertTrue(found[["cash_short", "owes_more", "no_sales"]].isna().all(axis=None))

    def test_a_report_counts_from_the_session_after_filing_until_it_is_old(self):
        found = pd.DataFrame({"cik": [1, 1, 1], "filed": pd.to_datetime(["2024-05-10", "2024-08-09", "2024-08-20"]),
                              "period": pd.to_datetime(["2024-03-31", "2024-06-30", "2024-03-31"]), "cash_short": [True, False, True],
                              "more_shares": [True, pd.NA, pd.NA], "owes_more": pd.NA, "no_sales": pd.NA})
        found = found.astype(dict.fromkeys(statements.SIGNS, "boolean"))
        when = ["2024-05-10", "2024-05-13", "2024-08-09", "2024-08-12", "2024-08-21", "2025-03-27", "2025-03-28"]
        days = pd.DataFrame({"session": pd.to_datetime(when), "ticker": "A"})
        days = pd.concat([days.iloc[::-1], days.assign(ticker="NOBODY"), days.assign(ticker="A~1")], ignore_index=True)
        out = statements.attach(days, found, {"A": 1})
        self.assertEqual(out[["session", "ticker"]].to_numpy().tolist(), days[["session", "ticker"]].to_numpy().tolist())
        for ticker in ("A", "A~1"):
            own = out[out.ticker == ticker].sort_values("session")
            # The old report filed again in August does not replace the newer one.
            self.assertEqual(own.cash_short.tolist(), [pd.NA, True, True, False, False, False, pd.NA])
            # The newer report gives no share count, so the older one stands until it is 270 days old.
            self.assertEqual(own.more_shares.tolist(), [pd.NA, True, True, True, True, pd.NA, pd.NA])
        self.assertTrue(out[out.ticker == "NOBODY"][list(statements.SIGNS)].isna().all(axis=None))

    def test_each_file_is_asked_for_once_with_the_address_and_a_refusal_ends_it(self):
        asked = []

        def get(url, contact):
            asked.append((url, contact))
            if len(asked) == 3:
                raise PermissionError("403")
            return b"zip"
        with self.assertRaises(ValueError):
            statements.download(None, self.folder, get)
        self.assertEqual(asked, [])
        with self.assertRaises(PermissionError):
            statements.download("me@example.com", self.folder, get, sleep=lambda s: None)
        self.assertEqual(len(asked), 3)
        self.assertEqual(asked[0], ("https://www.sec.gov/files/dera/data/financial-statement-data-sets/2023q2.zip", "me@example.com"))
        self.assertEqual(statements.download("me@example.com", self.folder, get, sleep=lambda s: None), 12)
        self.assertEqual(len({url for url, _ in asked}), 14)
        self.assertEqual(statements.download("me@example.com", self.folder, get), 0)


if __name__ == "__main__":
    unittest.main()
