"""Do the results hold once companies that were delisted are put back?

Every price test so far used Yahoo, which drops a company when it leaves the exchange. So the tests saw
only the stocks that were still listed in late 2026. This adds the ones that were removed since June 2024
and runs the same tests again, unchanged. Written on 2026-12-24, before any price of a removed stock was
seen, apart from the first and last day of 22 well-known ones.

Who counts as removed: companies with a delisting notice (Form 25) at the SEC, a report filed before it,
and a stock symbol on that report's cover page. Shell companies waiting for a merger (SIC 6770) are left out, because they trade near $10
until they merge. A company Yahoo still has, under this symbol or a new one, is not added twice.

Prices: Alpaca, all U.S. exchanges together, adjusted for splits. Days off the exchange are not included.

Good enough to use, or the work stops here:
A. At least 85% of the companies with a cover page symbol that is a common stock have prices.
B. The two sources agree: for 120 stocks that both have, picked at random, at least 98% of the days get the
   same answer to "did it fall sharply", and the overall rate differs by less than half a point.

What is compared, old against new:
1. How often stocks fell sharply, on all days and on calm days.
2. The alert rule against similar days, and the model against prior swings alone. The model is trained again
   by the same steps, for this comparison only. The frozen live model is not touched.
3. Every sign shown on the page, by its own original pass mark.

A sign on the page that no longer passes is reported as failed. Signs that failed before stay failed, whatever
they do here: this is a check on what is shown, not a second chance.

The last ten sessions before a removal have no ten-session outcome, and the rule leaves them out. For a
bankrupt company those are the worst days. So a range is given too: once as if none of those days fell sharply,
and once as if all of them did where the last price was $1 or less.

Changed after looking at the data and before any result: how a company is recognized as already there, and days
without a trade are dropped. Both are explained where they happen.
"""
import gzip
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from ..storage import atomic_text, save_json
from . import MARKET_DIR, events, market, past

FULL_DIR, PRICES = MARKET_DIR.parent / "market_full", MARKET_DIR.parent / "gone"
SUFFIX = ".gone"  # Old symbols are often given to another company, so removed ones get their own name.
COVERED, SAME_ANSWER, SAME_RATE, SHARED, DAYS, RECENT = .85, .98, .005, .5, 20, 250
FIELDS = {"o": "Open", "h": "High", "l": "Low", "c": "Close", "v": "Volume"}


def splits(raw, adjusted):
    """The split on each day, from how the raw and the adjusted close drift apart. Zero when there was none."""
    ratio = (raw / adjusted).to_numpy(float)
    step = np.r_[1., ratio[:-1] / ratio[1:]]
    # Rounded prices move the ratio a little. A real split moves it by a tenth or more.
    return np.where(np.isfinite(step) & (np.abs(np.log(step)) > np.log(1.1)), np.round(step, 4), 0.)


def tidy(rows, adjusted, name, removed):
    """One stock in the same form as the Yahoo files. `rows` are raw bars and `adjusted` split-adjusted ones."""
    if not rows or not adjusted:
        return pd.DataFrame()
    raw, out = pd.DataFrame(rows).set_index("t"), pd.DataFrame(adjusted).set_index("t")
    out = out.loc[~out.index.duplicated()].join(raw.loc[~raw.index.duplicated(), "c"].rename("raw"), how="inner").sort_index()
    out["Stock Splits"] = splits(out.raw, out.c)
    out = out.rename(columns=FIELDS).reset_index()
    out["date"] = pd.to_datetime(out.t, utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    out = out[out.date <= pd.Timestamp(removed) + pd.Timedelta(days=10)]
    # Once trading stops, the source repeats the last price with no volume. Those are not trading days.
    out = out[out.Volume.gt(0)]
    # A gap of half a year means the symbol belonged to someone else before it.
    away = out.date.diff().dt.days.gt(180)
    if away.any():
        out = out[out.date >= out.date[away].iloc[-1]]
    return out.assign(ticker=name)[["ticker", "date", *market.FIELDS]].astype({f: "float64" for f in market.FIELDS}).reset_index(drop=True)


def on_tape(long):
    """The price that was printed that day, with later splits undone."""
    fixed = long.sort_values(["ticker", "date"], ignore_index=True)
    logs = np.log(fixed["Stock Splits"].where(fixed["Stock Splits"].gt(0), 1.))
    after = logs[::-1].groupby(fixed.ticker[::-1]).cumsum()[::-1] - logs
    return fixed.assign(tape=(fixed.Close * np.exp(after)).round(2))


def _moves(long, dates):
    """Daily changes, days by stocks. Tiny ones are left out, because many stocks share them by chance."""
    table = long.pivot_table(index="date", columns="ticker", values="Close").pct_change(fill_method=None).reindex(dates)
    return table.where(table.abs().ge(.004) & table.abs().le(3)).astype("float32")


def already_there(gone, listed):
    """Removed stocks that the old data also has, under any symbol: a rename, a move or a new holding company.

    The first version compared prices and volumes. Before any result was looked at, it turned out to miss
    clear renames, because dividends and later splits change the old prices Yahoo shows. Daily changes stay.
    At least `DAYS` days must match: a few quiet days can match a bond by chance.
    """
    recent = gone[gone.groupby("ticker").date.rank(ascending=False) <= RECENT]
    dates = pd.DatetimeIndex(np.sort(recent.date.unique()))
    ours, theirs = _moves(recent, dates), _moves(listed[listed.date.between(dates[0] - pd.Timedelta(days=7), dates[-1])], dates)
    names, theirs, rows = theirs.columns, theirs.to_numpy(), []
    for ticker in ours:
        own = ours[ticker].to_numpy()
        days = np.flatnonzero(~np.isnan(own))
        part = theirs[days]
        shared, same = (~np.isnan(part)).sum(0), (np.abs(part - own[days, None]) < .004).sum(0)
        share = np.where(same >= DAYS, same / np.maximum(shared, 1), 0)
        best = int(share.argmax())
        rows.append((ticker, names[best], int(same[best]), int(shared[best]), float(share[best])))
    found = pd.DataFrame(rows, columns=["ticker", "listed_as", "same", "shared", "share"])
    return found.assign(twice=found.share >= SHARED)


def agree(yahoo, alpaca):
    """The same stocks from both sources, through the whole pipeline."""
    a, b = (events.panel(long)[0] for long in (yahoo, alpaca))
    both = a[a.known].merge(b[b.known], on=["session", "ticker"], suffixes=("", "_new"))
    return {"stocks": int(both.ticker.nunique()), "days": len(both), "same_answer": float((both.reversal == both.reversal_new).mean()),
            "fell": float(both.reversal.mean()), "fell_new": float(both.reversal_new.mean()), "same_alert": float((both.alert == both.alert_new).mean()),
            "found": len(both) / max(int(a.known.sum()), 1)}


def last_days(panel):
    """The range the unknown outcomes of removed stocks could move the rate by."""
    gone = panel.ticker.str.endswith(SUFFIX)
    unknown = panel[gone & ~panel.known]
    final = panel[gone].sort_values("session").groupby("ticker").price.last()
    cheap = unknown.ticker.map(final).le(1).sum()
    fell, days = panel[panel.known].reversal.sum(), int(panel.known.sum())
    return {"unknown_days": len(unknown), "under_a_dollar": int(cheap), "if_none_fell": float(fell / (days + len(unknown))),
            "if_cheap_ones_fell": float((fell + cheap) / (days + len(unknown)))}


def combine(gone, ciks, folder=MARKET_DIR, full=FULL_DIR):
    """A second market folder: every old file, plus the removed stocks. The old folder is only read."""
    folder, full = Path(folder), Path(full)
    if full.resolve() == folder.resolve():
        raise ValueError("The combined data needs its own folder")
    for part in ("", "earlier"):
        (full / part).mkdir(parents=True, exist_ok=True)
        for path in (folder / part).glob("bars_*.parquet"):
            shutil.copy2(path, full / part / path.name)
    recent = gone.date >= market.START
    gone[recent].to_parquet(full / "bars_gone.parquet", index=False)
    gone[~recent].to_parquet(full / "earlier" / "bars_gone.parquet", index=False)
    (full / "filings").mkdir(exist_ok=True)
    names = json.loads((folder / "filings" / "companies.json").read_text(encoding="utf-8"))
    atomic_text(full / "filings" / "companies.json", json.dumps(names | {t: int(c) for t, c in ciks.items()}))
    save_json(full / "gone.json", {"stocks": int(gone.ticker.nunique()), "days": len(gone)})
    return full


def build(folder=MARKET_DIR, prices=PRICES, full=FULL_DIR):
    """Check the downloaded prices, and only if both checks pass, make the combined folder.

    Afterwards run `lab build`, `filings`, `past` and `statements` with `--folder` set to it.
    """
    prices, wanted = Path(prices), []
    for job in json.loads((prices / "jobs.json").read_text(encoding="utf-8")):
        wanted.append(json.loads(gzip.decompress((prices / "prices" / f"{job['name']}.json.gz").read_bytes())))
    removed, control = ([s for s in wanted if s["name"].endswith(SUFFIX) == own] for own in (True, False))
    listed, end = past.history(folder), pd.Timestamp(control[0]["end"])
    both = pd.concat([tidy(s["raw"], s["adjusted"], s["symbol"], s["removed"]) for s in control], ignore_index=True)
    same = agree(listed[listed.ticker.isin(both.ticker) & listed.date.between(market.START, end)], both[both.date >= market.START])
    checks = {"covered": sum(s["days"] > 0 for s in removed) / len(removed)} | same
    if checks["covered"] < COVERED or same["same_answer"] < SAME_ANSWER or abs(same["fell"] - same["fell_new"]) >= SAME_RATE:
        return {"state": "stopped"} | checks
    gone = pd.concat([tidy(s["raw"], s["adjusted"], s["name"], s["removed"]) for s in removed], ignore_index=True)
    found = already_there(gone, listed)
    gone = gone[~gone.ticker.isin(found.ticker[found.twice])]
    kept = set(gone.ticker)
    combine(gone, {s["name"]: s["cik"] for s in removed if s["name"] in kept}, folder, full)
    return {"state": "complete", "already_there": int(found.twice.sum()), "added": len(kept)} | checks
