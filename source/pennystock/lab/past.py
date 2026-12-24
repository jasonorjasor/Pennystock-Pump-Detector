"""Do a stock's age, its past or its insiders warn of a sharp fall before the price shows it?

Paid tools and regulators point at new foreign listings, repeated reverse splits, insiders selling and
long collapses. The signs and the pass mark below were written and committed before any result was seen.

The pass mark is the one in `filings.py`, with two changes. A quiet day here has no warning sign on the
stock check at all, so neither a price sign nor one of its two filing signs, because a new sign must add
to what the page already says. Seven signs are tested, so each interval is 99.3% wide.

Nothing is tuned: each sign has one definition, and a sign that fails is not tried again with another.
"""
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from ..sec import SHOWN
from ..storage import save_json
from . import MARKET_DIR, events, filings, market

START = "2022-06-01"  # Two years before the first rated day, for the two-year sign.
YEAR, MONTH, RECENT = 250, 20, 30  # Sessions.
FOREIGN = ("20-F", "20-F/A", "6-K", "6-K/A", "F-1", "F-1/A", "F-3", "F-3/A")  # Forms only foreign companies file.
SIGNS = {
    "new": "First traded less than a year ago",
    "new_foreign": "First traded less than a year ago, and files with the SEC as a foreign company",
    "merged_twice": "Two or more reverse splits in two years",
    "lost_90": "Worth a tenth or less of its price a year ago",
    "doubled_before": "Doubled within six sessions in the past year, but not in the past month",
    "under_dollar": "Under $1 on each of the last 30 sessions, which is when an exchange may act",
    "insiders": "An insider gave notice of a sale (Form 144) in the last 30 sessions",
}
WIDE = {"quantiles": (.05 / 14, 1 - .05 / 14), "draws": 10_000}


def history(folder=MARKET_DIR):
    """Both downloads together, raw."""
    return pd.concat([market.load(Path(folder) / "earlier"), market.load(folder)], ignore_index=True)


def price_signs(days, long, opened=None):
    """Add one column per price sign, using only what was known at each session's close.

    `opened` is the first date the prices could have had, one for each ticker if they differ. A stock
    whose prices start later than that is new. Four more columns hold the numbers behind the signs:
    `listed`, `year` (price against a year ago), `doubled_on` and `since` (change from that day to now).
    """
    base = days.ticker.str.split("~").str[0]
    opened = base.map(opened) if isinstance(opened, pd.Series) else long.date.min()
    long = long[long.ticker.isin(base.unique())]
    # `repair` renames prices it cannot join up, but the company and its splits stay the same.
    listed = base.map(long.groupby("ticker").date.min())
    merged = long[long["Stock Splits"].gt(0) & long["Stock Splits"].lt(1)].assign(one=1.0)
    m = events.matrices(events.repair(long)[0])
    grid, close, held = m["Close"].index, m["Close"], m["Close"].ffill(limit=5)
    row = grid.get_indexer(days.session)

    def at(table, names, rows=row):
        column = table.columns.get_indexer(names)
        found = (rows >= 0) & (column >= 0)
        return np.where(found, table.to_numpy(float)[np.where(found, rows, 0), np.where(found, column, 0)], np.nan) if len(table.columns) else np.full(len(names), np.nan)

    merges = merged.pivot_table(index="date", columns="ticker", values="one", aggfunc="max").reindex(grid).fillna(0).rolling(2 * YEAR, min_periods=1).sum()
    # The row of the latest doubling, as it was known a month later.
    rows = close.mul(0).add(np.arange(len(grid)), axis=0)
    last = at(rows.where(close / close.shift(6) >= 2).ffill().shift(MONTH + 1), days.ticker)
    doubled = row - last <= YEAR
    then = np.where(doubled, last, -1).astype(int)
    now = at(held, days.ticker)
    under = m["traded"].ffill(limit=5).lt(1).astype(float).rolling(RECENT).sum()
    out = days.assign(listed=listed, year=now / at(held.shift(YEAR), days.ticker), since=now / at(held, days.ticker, then) - 1,
                      doubled_on=np.where(doubled, grid.to_numpy()[then], np.datetime64("NaT")))
    return out.assign(new=(row - grid.searchsorted(listed) < YEAR) & (listed > opened + pd.Timedelta(days=7)).to_numpy(), doubled_before=doubled,
                      lost_90=out.year <= .1, merged_twice=at(merges, base) >= 2, under_dollar=at(under, days.ticker) == RECENT)


def attach(days, long, filed):
    """Every sign, from prices and filings."""
    out = price_signs(days, long).drop(columns=["listed", "year", "since", "doubled_on"])
    own = {name: filings.SIGNS[name] for name in SHOWN}
    out = filings.attach(out, filed, signs=own | {"insiders": (("144",), RECENT, 1), "foreign": (FOREIGN, 10_000, 1)})
    return out.assign(new_foreign=out.new & out.foreign)


def prepare(folder=MARKET_DIR):
    from ..check import steps
    folder = Path(folder)
    panel, estimates = pd.read_parquet(folder / "panel.parquet"), pd.read_parquet(folder / "predictions.parquet", columns=["session", "ticker", "boosted"])
    days = panel[panel.known].merge(estimates, on=["session", "ticker"], how="left", validate="one_to_one")
    days["quiet"] = np.logical_and.reduce([reached == 0 for reached in steps(days).values()])
    days = attach(days, history(folder), filings.load(folder))
    return days.assign(quiet=days.quiet & ~days[list(SHOWN)].any(axis=1))


def download(folder=MARKET_DIR, **options):
    """Two earlier years of prices for the stocks in the panel. Finished files are not asked for again."""
    folder = Path(folder)
    symbols = sorted(set(pd.read_parquet(folder / "panel.parquet", columns=["ticker"]).ticker.str.split("~").str[0]))
    return market.download(json.loads((folder / "plan.json").read_text(encoding="utf-8"))["start"], symbols, START, folder / "earlier", **options)


def _judge(path, name):
    return filings.judge(pd.read_parquet(path), name, WIDE)


def evaluate(folder=MARKET_DIR):
    folder = Path(folder)
    days, path = prepare(folder), folder / "past_days.parquet"
    days[["session", "ticker", "known", "reversal", "return_10d", "prior_volatility", "boosted", "quiet", *SIGNS]].to_parquet(path, index=False)
    quiet = days[days.quiet]
    with ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn")) as pool:
        signs = {name: pool.submit(_judge, path, name) for name in SIGNS}
        signs = {name: part.result() for name, part in signs.items()}
    result = {"first": str(days.session.min().date()), "last": str(days.session.max().date()), "days": len(days), "stocks": int(days.ticker.nunique()),
              "fell": float(days.reversal.mean()), "quiet_days": len(quiet), "quiet_fell": float(quiet.reversal.mean()), "signs": signs}
    save_json(folder / "past.json", result)
    return result
