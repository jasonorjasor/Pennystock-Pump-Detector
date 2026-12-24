"""Do a company's own numbers warn of a sharp fall before the price shows it?

Paid tools lead with two things the stock check does not cover: how soon a company runs out of cash,
and how fast it adds shares. Two more are asked by anyone sensible: does it owe more than it owns, and
does it sell anything? The numbers come from the reports companies file with the SEC, which publishes
them as one file per quarter.

The four signs, their limits and the pass mark were committed before any of these files was downloaded.
One source changed after looking at which fields the files hold, still before any link with prices: they
have no share counts from the cover page, so growth uses the average share count in the income statement.
Each report states it for its own period and for the same period a year before, on the same footing even
after a split, because accounting rules require it.

The pass mark is the one in `filings.py`, with two changes. A quiet day here has no warning sign on the
stock check at all, including the three signs from `past.py`, because a new sign must add to what the
page already says. Four signs are tested, so each interval is 98.75% wide. Nothing is tuned: each sign
has one definition, and a sign that fails is not tried again with another.

A report counts from the session after it was filed. Days are only used for a sign when the company's
latest number is known and at most 270 days old, because "not reported" is not the same as "fine".

Added after the first results, and before its own: the SEC publishes these files once a quarter, so the
stock check would learn each number up to three months late. `LATE` repeats the whole test as if every
number became known a week after its quarter ended. Only a sign that passes both ways could be shown.

Also added after the first results, and before its own: months of cash say nothing about banks, lenders
and funds, whose cash moves for other reasons. `FINANCE` leaves them out of that one sign.
"""
import json
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from ..storage import save_json
from . import MARKET_DIR, filings

PAGE = "files/dera/data/financial-statement-data-sets/{}q{}.zip"
FIRST, LAST = "2023Q2", "2026Q3"  # A year before the first rated day, to the newest file.
FRESH = pd.Timedelta(days=270)
MONTHS, GROWTH = 6, 1.5
LATE = pd.Timedelta(days=7)
FINANCE = (6000, 6799)  # Industry codes for finance, insurance and real estate.
SIGNS = {
    "cash_short": "Its latest report showed under six months of cash at the pace it was spending",
    "more_shares": "Its latest report showed at least half again as many shares as a year before, splits aside",
    "owes_more": "Its latest report showed it owed more than it owned",
    "no_sales": "Its latest report showed no sales",
}
WIDE = {"quantiles": (.05 / 8, 1 - .05 / 8), "draws": 10_000}

# The first tag a report uses decides. The second half of each list is the international standard (IFRS).
CASH = ("CashCashEquivalentsAndShortTermInvestments", "CashAndCashEquivalentsAtCarryingValue", "Cash",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "CashAndCashEquivalents")
INVESTED = ("ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
            "CurrentInvestments", "CurrentFinancialAssets")
OPERATIONS = ("NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
              "CashFlowsFromUsedInOperatingActivities")
OWNED = ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
         "EquityAttributableToOwnersOfParent", "Equity")
RESULT = ("NetIncomeLoss", "ProfitLoss", "OperatingIncomeLoss", "ProfitLossFromOperatingActivities")
SHARES = ("WeightedAverageNumberOfSharesOutstandingBasic", "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
          "WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageShares", "AdjustedWeightedAverageShares")
# Any line of income counts as sales, including a company's own tags. So do a gross profit and the cost of
# goods sold, because some companies label their sales line wrongly. Only a clear "none" is a sign.
SALES = r"^(?:GrossProfit|CostOf(?:Goods|Revenue|Sales|Services).*)$|^(?!Cost|Increase|Proceeds|Payment|Deferred|Gain|Depreciation|Unbilled)(?:.*Revenue.*|(?:Net)?Sales.*|InterestAndDividendIncomeOperating|.*LeaseIncome.*|PremiumsEarnedNet)$"
NEEDED = {*CASH, *INVESTED, *OPERATIONS, *OWNED, *RESULT, *SHARES}


def download(contact, folder=MARKET_DIR, get=filings._get, sleep=time.sleep):
    """One file per quarter. Finished files are kept and not asked for again; the first refusal ends the run."""
    if "@" not in (contact or ""):
        raise ValueError("The SEC asks for a contact email. Set SEC_CONTACT to the address you want to send it.")
    folder, fetched = Path(folder) / "statements", 0
    folder.mkdir(parents=True, exist_ok=True)
    for quarter in pd.period_range(FIRST, LAST, freq="Q"):
        path = folder / f"{quarter}.zip"
        if path.exists():
            continue
        if fetched:
            sleep(1)
        temporary = path.with_suffix(".partial")
        temporary.write_bytes(get(filings.SITE + PAGE.format(quarter.year, quarter.quarter), contact))
        temporary.replace(path)
        fetched += 1
        print(f"{quarter}: {path.stat().st_size / 1e6:.0f} MB", flush=True)
    return fetched


def read(path, ciks):
    """The numbers this test needs from one quarter: one row for each number in a report."""
    with zipfile.ZipFile(path) as files:
        reports = pd.read_csv(files.open("sub.txt"), sep="\t", usecols=["adsh", "cik", "sic", "form", "period", "filed"], dtype={"adsh": str, "form": str})
        reports = reports[reports.cik.isin(ciks) & reports.period.notna()]
        wanted, parts = set(reports.adsh), []
        columns = ["adsh", "tag", "ddate", "qtrs", "uom", "segments", "coreg", "value"]
        for part in pd.read_csv(files.open("num.txt"), sep="\t", usecols=columns, chunksize=1_000_000, quoting=3,
                                dtype={"adsh": str, "tag": str, "uom": str, "segments": str, "coreg": str, "value": str}):
            part = part[part.adsh.isin(wanted) & part.coreg.isna()]
            parts.append(part[part.tag.isin(NEEDED) | part.tag.str.match(SALES)])
    numbers = pd.concat(parts, ignore_index=True).drop(columns="coreg").merge(reports, on="adsh")
    # A few rows in each file have a tab inside a name, which shifts their columns. They list loans, not these numbers.
    numbers["value"] = pd.to_numeric(numbers.value, errors="coerce")
    numbers = numbers[numbers.value.notna()]
    for name in ("period", "filed", "ddate"):
        numbers[name] = pd.to_datetime(numbers[name].astype("int64").astype(str), format="%Y%m%d")
    return numbers


def _first(numbers, tags):
    """For each report, the value of the first of `tags` it uses, with its unit."""
    order = {tag: i for i, tag in enumerate(tags)}
    own = numbers[numbers.tag.isin(order) & numbers.segments.isna()]
    own = own.assign(order=own.tag.map(order)).sort_values(["adsh", "order", "uom"], kind="stable")
    return own.drop_duplicates("adsh").set_index("adsh")[["value", "uom", "qtrs"]]


def reports(numbers):
    """One row per report: when it was filed, what date it describes, and what it says."""
    about = numbers.drop_duplicates("adsh").set_index("adsh")[["cik", "sic", "filed", "period"]]
    now = numbers[numbers.ddate == numbers.period]
    held, spent = now[now.qtrs == 0], now[now.qtrs.between(1, 4)]
    # The longest stretch a report covers, such as nine months in the third quarter.
    longest = spent.sort_values("qtrs", ascending=False, kind="stable")
    cash, extra = _first(held, CASH), _first(held[held.tag.isin(INVESTED)], INVESTED)
    flow = _first(longest[longest.qtrs.eq(longest.groupby(["adsh", "tag"]).qtrs.transform("max"))], OPERATIONS)
    flow = flow[flow.uom.eq(cash.uom.reindex(flow.index))]
    extra = extra.value.where(extra.uom.eq(cash.uom.reindex(extra.index))).reindex(cash.index).fillna(0)
    burned, left = -flow.value / (3 * flow.qtrs), (cash.value + extra).reindex(flow.index)
    # A company that brings in cash cannot run out at that pace.
    out = about.assign(months=(left / burned.where(burned > 0)).where(burned > 0, np.inf).where(left.notna()))
    out["months"] = out.months.mask(out.sic.between(*FINANCE))
    out["owned"] = _first(held, OWNED).value
    # Known only for reports with an income statement.
    told = _first(spent, RESULT).index
    sold = spent.adsh[spent.tag.str.match(SALES) & spent.value.gt(0)]
    out["sales"] = pd.Series(told.isin(sold), index=told, dtype="boolean")
    out["growth"] = growth(numbers)
    return out.reset_index(drop=True).sort_values(["cik", "filed", "period"], ignore_index=True)


def growth(numbers):
    """Average shares in a report's newest stretch against the same stretch a year before, from the same report."""
    counts = numbers[numbers.tag.isin(SHARES) & numbers.uom.eq("shares") & numbers.qtrs.gt(0) & numbers.value.gt(0)]
    counts = counts.assign(segments=counts.segments.fillna(""), order=counts.tag.map({tag: i for i, tag in enumerate(SHARES)}))
    now, before = counts[counts.ddate == counts.period], counts[counts.ddate == counts.period - pd.offsets.MonthEnd(12)]
    pairs = now.merge(before, on=["adsh", "tag", "qtrs", "segments"], suffixes=("", "_old"))
    # A total wins over single classes of shares, then the preferred tag, then the shortest stretch.
    pairs["classes"] = pairs.segments.ne("")
    best = pairs.sort_values(["classes", "order", "qtrs"], kind="stable").drop_duplicates("adsh")
    pairs = pairs.merge(best[["adsh", "tag", "qtrs", "classes"]], on=["adsh", "tag", "qtrs", "classes"]).drop_duplicates(["adsh", "segments"])
    total = pairs.groupby("adsh")[["value", "value_old"]].sum()
    return total.value / total.value_old


def flags(table):
    """Each sign as true, false or unknown, for each report."""
    return table[["cik", "filed", "period"]].assign(
        cash_short=(table.months < MONTHS).astype("boolean").where(table.months.notna()),
        more_shares=(table.growth >= GROWTH).astype("boolean").where(table.growth.notna()),
        owes_more=(table.owned < 0).astype("boolean").where(table.owned.notna()), no_sales=~table.sales)


def published(found):
    """The same numbers, each known only once its quarter's file is out."""
    return found.assign(filed=found.filed.dt.to_period("Q").dt.end_time.dt.normalize() + LATE)


def attach(days, found, companies):
    """Add each sign as known the evening before: true, false, or unknown when no recent report says."""
    base = days.ticker.str.split("~").str[0]
    out = days.assign(cik=base.map(companies).astype("Int64"), order=np.arange(len(days))).sort_values("session", kind="stable")
    for name in SIGNS:
        own = found[found[name].notna()].sort_values(["filed", "period"], kind="stable")
        # An amended old report does not replace a newer one.
        own = own[own.period.eq(own.groupby("cik").period.cummax())]
        own = own.drop_duplicates(["cik", "filed"], keep="last")[["cik", "filed", "period", name]].astype({"cik": "Int64"})
        known = pd.merge_asof(out[["session", "cik"]].dropna(), own, left_on="session", right_on="filed", by="cik", allow_exact_matches=False)
        known.index = out.index[out.cik.notna()]
        out[name] = known[name].where(known.session - known.period <= FRESH).reindex(out.index)
    return out.sort_values("order").drop(columns=["order", "cik"])


def load(folder=MARKET_DIR):
    """Every report's numbers, from all downloaded quarters."""
    folder = Path(folder)
    saved = folder / "statements" / "reports.parquet"
    if not saved.exists():
        ciks, paths = set(_companies(folder).values()), sorted((folder / "statements").glob("*.zip"))
        with ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn")) as pool:
            numbers = pd.concat(pool.map(read, paths, [ciks] * len(paths)), ignore_index=True)
        reports(numbers).to_parquet(saved, index=False)
    return pd.read_parquet(saved)


def _companies(folder):
    return json.loads((Path(folder) / "filings" / "companies.json").read_text(encoding="utf-8"))


def prepare(folder=MARKET_DIR, late=False):
    """The tested days from `past.py`, up to the last day whose reports are in the files."""
    folder = Path(folder)
    days, companies = pd.read_parquet(folder / "past_days.parquet"), _companies(folder)
    days = days[days.session <= pd.Period(LAST).end_time].reset_index(drop=True)
    days["quiet"] &= ~days[["new", "lost_90", "doubled_before"]].any(axis=1)
    found = flags(load(folder))
    return attach(days, published(found) if late else found, companies)


def _judge(path, name):
    days = pd.read_parquet(path)
    known = days[days[name].notna()]
    return {"known": len(known) / len(days)} | filings.judge(known.astype({name: bool}), name, WIDE)


def evaluate(folder=MARKET_DIR):
    folder = Path(folder)
    days, tested = prepare(folder), {}
    with ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn")) as pool:
        for when, table in (("at_once", days), ("late", prepare(folder, late=True))):
            path = folder / f"statement_days_{when}.parquet"
            table.to_parquet(path, index=False)
            tested[when] = {name: pool.submit(_judge, path, name) for name in SIGNS}
        tested = {when: {name: part.result() for name, part in parts.items()} for when, parts in tested.items()}
    signs = {name: tested["at_once"][name] | {"late": tested["late"][name], "shown": all(tested[when][name]["useful"] for when in tested)} for name in SIGNS}
    quiet = days[days.quiet]
    result = {"first": str(days.session.min().date()), "last": str(days.session.max().date()), "days": len(days), "stocks": int(days.ticker.nunique()),
              "fell": float(days.reversal.mean()), "quiet_days": len(quiet), "quiet_fell": float(quiet.reversal.mean()), "signs": signs}
    save_json(folder / "statements.json", result)
    return result
