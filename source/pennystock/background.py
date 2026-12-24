"""A stock's past year for the stock check: a collapse, a recent listing, or an earlier doubling.

These are the three signs that passed `lab past`, measured by the same code. They need a year of prices,
and the daily run downloads only a few months. So a year is kept in one local file, which each run
extends with the prices it already has. Only stocks missing from the file have their year downloaded.
"""
from pathlib import Path

import pandas as pd

from .lab import past

FILE = "year.parquet"  # Yahoo's prices, so it is never shared or served.
KEPT = pd.Timedelta(days=440)  # A little over the 271 sessions the signs need.
SIGNS = ("lost_90", "new", "doubled_before")


def join(older, bars):
    """One history for each stock in both, on today's scale.

    A split since then changes a stock's whole adjusted history, so older prices are matched to the new
    ones on the first day both have. Stocks without such a day are left out: they cannot be joined up.
    """
    both = older[["ticker", "date", "Close"]].merge(bars[["ticker", "date", "Close"]], on=["ticker", "date"], suffixes=("_old", ""))
    both = both.sort_values("date").groupby("ticker").first()
    scale = (both.Close / both.Close_old).rename("scale")
    before = older.join(scale, on="ticker", how="inner")
    before = before[before.date < before.ticker.map(bars.groupby("ticker").date.min())]
    before = before.assign(Volume=before.Volume / before.scale, **{f: before[f] * before.scale for f in ("Open", "High", "Low", "Close")})
    return pd.concat([before.drop(columns="scale"), bars[bars.ticker.isin(scale.index)]], ignore_index=True)


def update(bars, day, folder, fetch):
    """A year of prices for the stocks in `bars`, kept for the next run. A stock that could not be completed is left out."""
    path, start = Path(folder) / FILE, day - KEPT
    older = pd.read_parquet(path) if path.exists() else bars.iloc[:0]
    joined = join(older, bars)
    missing = sorted(set(bars.ticker) - set(joined.ticker))
    if missing:
        # Through today, so that a stock that only just started trading still answers.
        added, _ = fetch(missing, str(start.date()), str((day + pd.Timedelta(days=1)).date()))
        joined = pd.concat([joined, added], ignore_index=True) if len(added) else joined
    # Stocks whose prices did not arrive today stay for tomorrow.
    kept = pd.concat([older[~older.ticker.isin(bars.ticker)], joined], ignore_index=True)
    kept = kept[kept.date >= start].reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".partial")
    kept.to_parquet(temporary, index=False)
    temporary.replace(path)
    return kept


def _share(lost):
    return "more than 99%" if lost > .99 else f"{lost:.0%}"


def _words(row):
    """{sign: how to say it} for one stock."""
    said = {}
    if row.lost_90:
        said["lost_90"] = f"Lost {_share(1 - row.year)} of its value in a year"
    if row.new:
        said["new"] = f"Only started trading in {row.listed:%B %Y}"
    if row.doubled_before:
        said["doubled_before"] = f"Already doubled within days once, in {row.doubled_on:%B %Y}" + (f", and is down {_share(-row.since)} since" if row.since <= -.1 else "")
    return said


def signs(last, year, day):
    """{ticker: {sign: words}} for every stock in `year`. `last` has each stock's latest session."""
    wanted = last.loc[last.ticker.isin(year.ticker), ["session", "ticker"]].reset_index(drop=True)
    if wanted.empty:
        return {}
    opened = pd.Series(day - KEPT, index=wanted.ticker.unique())
    return {row.ticker: _words(row) for row in past.price_signs(wanted, year, opened).itertuples()}
