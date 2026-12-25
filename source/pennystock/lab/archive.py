"""Backtest: Reddit mentions with exact times against penny stock prices, July 2022 to December 2024.

Written on 2026-12-24 after counting mentions, and before comparing any of them with a price.

Mentions: "Antikythera data release v1" by Kevin Quiring, CC BY 4.0, doi.org/10.5281/zenodo.22262036. One row for
each stock named in six finance subreddits, r/wallstreetbets among them. r/pennystocks is not one of them. The file is
only read. It has no post text, and author names are scrambled.

Days: every day a stock closed at $5 or less with $250,000 traded on a typical day, as in the rest of the lab.
Talk: different accounts that named the stock after the last close and up to this one. Accounts that named more than
50 stocks in a quarter are dropped. So are symbols that are also ordinary words or terms: those with 50 or more
mentions of which under 2% were written with a dollar sign.

1. When do people talk? Accounts per session from ten before to ten after each first one-day rise of 20% in 20
   sessions, and by exact stretch of time around it. Described, not judged. Every jump counts, including those
   nobody mentioned.
2. What follows? A loud day has at least 3 accounts and would be a one-in-a-hundred day for that stock
   (`surprise` of 2 or more). It is a useful warning only if sharp falls follow at least 1.3 times as often as on
   other days, more often in every half-year, on at least 30 stocks in each, and still more often than on days in
   the same half-year with a similar move that day and similar swings before (95% interval, resampling stocks).
   Closing prices after 1, 5 and 10 sessions are shown beside it.

A sign that fails is not tried again another way. Companies delisted before 2026 are missing from both sources.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from ..calendar import calendar
from ..storage import save_json
from ..tracker.signals import assign_sessions, surprise
from . import MARKET_DIR, events, model, past

FIRST, LAST = "2022-07-01", "2024-12-13"
JUMP, APART, AROUND, BASE = .2, 20, 10, 20
LOUD, ACCOUNTS, RATIO, STOCKS = 2.0, 3, 1.3, 30
BUSY_ACCOUNT, WORD_MENTIONS, WORD_SHARE = 50, 50, .02
MOVES = [-np.inf, -.05, 0, .05, .1, .2, .5, np.inf]
STRETCHES = ("day_before", "night_before", "early", "trading", "night_after", "day_after")
EARLY = pd.Timedelta(hours=5.5)  # Trading starts at 4:00, this long before the market opens at 9:30.


def read_mentions(path, tickers):
    table = pd.read_parquet(path, columns=["author_hash", "time", "ticker", "unit_type"]).rename(columns={"author_hash": "author"})
    table["when"] = pd.to_datetime(table.time, unit="s", utc=True)
    table = table[table.when.ge(pd.Timestamp(FIRST, tz="UTC") - pd.Timedelta(days=60))]
    quarter = table.when.dt.year * 4 + table.when.dt.quarter
    table = table[table.groupby([table.author, quarter]).ticker.transform("nunique").le(BUSY_ACCOUNT)]
    table = table[table.ticker.isin(tickers)]
    share = table.unit_type.eq("cashtag").groupby(table.ticker).agg(["mean", "size"])
    words = share.index[share["size"].ge(WORD_MENTIONS) & share["mean"].lt(WORD_SHARE)]
    return table.loc[~table.ticker.isin(words), ["author", "when", "ticker"]].reset_index(drop=True), sorted(words)


def per_session(mentions, hours, tickers):
    """Different accounts for each session and stock. The file is complete, so a stock not named has zero."""
    session = assign_sessions(mentions.when, hours.market_close)
    counts = mentions.assign(session=session).dropna(subset=["session"]).groupby(["session", "ticker"]).author.nunique().unstack(fill_value=0)
    return counts.reindex(index=hours.index, columns=sorted(tickers), fill_value=0).fillna(0)


def loud_days(counts):
    """Each session's surprise against the 20 before. Only sessions with enough accounts are worked out."""
    values, out = counts.to_numpy(float), np.zeros(counts.shape)
    for i, j in np.argwhere(values >= ACCOUNTS):
        if i >= BASE:
            out[i, j] = surprise(values[i, j], values[i - BASE:i, j])
    return pd.DataFrame(out >= LOUD, index=counts.index, columns=counts.columns)


def first_jumps(days, grid):
    rose = days[days["return"].ge(JUMP)].sort_values(["ticker", "session"])
    place = pd.Series(grid.get_indexer(rose.session), index=rose.index)
    rose = rose[place.groupby(rose.ticker).diff().fillna(APART + 1).gt(APART)]
    return rose[place[rose.index].between(AROUND + BASE, len(grid) - AROUND - 1)][["ticker", "session"]].reset_index(drop=True)


def _interval(values, tickers, draws=5000):
    """Mean and 95% interval, resampling whole stocks."""
    sums = pd.DataFrame({"v": np.asarray(values, float), "t": np.asarray(tickers)}).groupby("t").v.agg(["sum", "size"]).to_numpy(float)
    rng, drawn = np.random.default_rng(0), []
    for _ in range(draws):
        s = sums[rng.integers(0, len(sums), len(sums))].sum(0)
        drawn.append(s[0] / s[1])
    return {"mean": float(np.mean(np.asarray(values, float))), "ci": np.quantile(drawn, [.025, .975]).tolist()}


def timeline(jumps, counts, mentions, hours):
    grid, by = counts.index, {t: g for t, g in mentions.groupby("ticker")}
    paths, rows = [], []
    for ticker, session in jumps.itertuples(index=False):
        i = grid.get_loc(session)
        paths.append(counts[ticker].to_numpy()[i - AROUND:i + AROUND + 1])
        (o, c), (o1, c1), c0, c00 = hours.iloc[i], hours.iloc[i + 1], hours.market_close.iloc[i - 1], hours.market_close.iloc[i - 2]
        ends = ((c00, c0), (c0, o - EARLY), (o - EARLY, o), (o, c), (c, o1), (o1, c1))
        own = by.get(ticker)
        rows.append([0 if own is None else own[own.when.gt(a) & own.when.le(b)].author.nunique() for a, b in ends])
    paths, table = np.array(paths, float), pd.DataFrame(rows, columns=STRETCHES)
    before, after = table.day_before + table.night_before, table.night_after + table.day_after
    return {"jumps": len(jumps), "stocks": int(jumps.ticker.nunique()), "never_named": float((paths.sum(1) == 0).mean()),
            "accounts_by_session": {str(k - AROUND): float(v) for k, v in enumerate(paths.mean(0))},
            "named_by_session": {str(k - AROUND): float(v) for k, v in enumerate((paths > 0).mean(0))},
            "accounts": table.mean().to_dict(), "named": table.gt(0).mean().to_dict(),
            "after_minus_before": _interval(after - before, jumps.ticker),
            "first_named_in_window": {"before": float(((paths[:, :AROUND].sum(1) > 0) & (paths.sum(1) > 0)).mean()),
                                      "jump_day": float(((paths[:, :AROUND].sum(1) == 0) & (paths[:, AROUND] > 0)).mean()),
                                      "after": float(((paths[:, :AROUND + 1].sum(1) == 0) & (paths.sum(1) > 0)).mean())}}


def judge(days):
    """`days` needs loud, reversal, return, prior_volatility and the later returns."""
    half = days.session.dt.year.astype(str) + np.where(days.session.dt.month <= 6, " first half", " second half")
    swing = days.groupby(half).prior_volatility.rank(pct=True).mul(5).clip(upper=4.99).astype(int)
    cell = half + "|" + pd.cut(days["return"], MOVES).astype(str) + "|" + swing.astype(str)
    loud, calm = days[days.loud], days[~days.loud]
    alike = calm.groupby(cell[~days.loud]).agg(size=("reversal", "size"), reversal=("reversal", "mean"), **{f"r{n}": (f"r{n}", "median") for n in (1, 5, 10)})
    mine = alike[alike["size"].ge(20)].reindex(cell[days.loud])
    ok = mine["size"].notna().to_numpy()
    halves = pd.DataFrame({"fell": loud.groupby(half).reversal.mean(), "others_fell": calm.groupby(half).reversal.mean(), "stocks": loud.groupby(half).ticker.nunique()})
    extra = _interval(loud.reversal[ok].to_numpy(float) - mine.reversal[ok].to_numpy(float), loud.ticker[ok])
    result = {"loud_days": len(loud), "stocks": int(loud.ticker.nunique()), "fell": float(loud.reversal.mean()), "others_fell": float(calm.reversal.mean()),
              "similar_fell": float(mine.reversal[ok].mean()), "matched": float(ok.mean()), "extra": extra, "by_half": halves.to_dict("index"),
              "already_up_20": float((loud["return"].ge(JUMP) | loud.return_5d.ge(JUMP)).mean()),
              "median_after": {str(n): {"loud": float(loud[f"r{n}"].median()), "others": float(calm[f"r{n}"].median()), "similar": float(mine[f"r{n}"].mean())} for n in (1, 5, 10)}}
    result["passed"] = {"enough": bool(halves.stocks.min() >= STOCKS), "often": bool(result["fell"] >= RATIO * result["others_fell"]),
                        "every_half": bool((halves.fell > halves.others_fell).all()), "beyond_the_move": extra["ci"][0] > 0}
    return result | {"useful": all(result["passed"].values())}


def stricter(days, groups=40):
    """Added after the first result, to try to break it: the same comparison against a price model's estimate.

    The model is the lab's own, and each half-year is estimated by a model that never saw it. `rose` is a gain of
    20% or more after ten sessions, because a sign of big moves both ways is not a warning.
    """
    from ..check import steps
    half = days.session.dt.year * 2 + (days.session.dt.month > 6)
    x, estimate = model.inputs(days), np.zeros(len(days))
    for each in half.unique():
        unseen = half.eq(each).to_numpy()
        fitted = model.models()["boosted"].fit(x[~unseen], days.reversal[~unseen].astype(int))
        estimate[unseen] = fitted.predict_proba(x[unseen])[:, 1]
    days = days.assign(estimate=estimate, rose=days.r10.ge(JUMP), calm=np.logical_and.reduce([reached == 0 for reached in steps(days).values()]))
    famous = days[days.loud].ticker.value_counts().index[:12]
    parts = {"all": days, "calm_price": days[days.calm], "without_12_most_named": days[~days.ticker.isin(famous)]}
    result = {}
    for name, part in parts.items():
        cell = half[part.index].astype(str) + "|" + part.groupby(half[part.index]).estimate.rank(pct=True).mul(groups).clip(upper=groups - .01).astype(int).astype(str)
        alike = part[~part.loud].groupby(cell[~part.loud])[["reversal", "rose"]].mean().reindex(cell[part.loud])
        loud = part[part.loud]
        result[name] = {"loud_days": len(loud), "stocks": int(loud.ticker.nunique())} | {
            what: {"loud": float(loud[what].mean()), "similar": float(alike[what].mean()),
                   "extra": _interval(loud[what].to_numpy(float) - alike[what].to_numpy(float), loud.ticker)} for what in ("reversal", "rose")}
    return result


def prepare(path, folder=MARKET_DIR):
    long = past.history(folder)
    days, wide = events.panel(long[long.date < "2025-01-20"])
    days = days[days.session.between(FIRST, LAST) & days.known].reset_index(drop=True)
    hours = calendar().schedule(start_date="2022-05-20", end_date=LAST)[["market_open", "market_close"]]
    hours.index = pd.DatetimeIndex(hours.index).tz_localize(None).astype(days.session.dtype)
    mentions, words = read_mentions(path, days.ticker.unique())
    days = days[~days.ticker.isin(words)].reset_index(drop=True)
    counts = per_session(mentions, hours, days.ticker.unique())
    close = wide["Close"]
    row, column = close.index.get_indexer(days.session), close.columns.get_indexer(days.series)
    for n in (1, 5, 10):
        days[f"r{n}"] = (close.shift(-n) / close - 1).to_numpy()[row, column]
    loud = loud_days(counts)
    at = counts.index.get_indexer(days.session), counts.columns.get_indexer(days.ticker)
    return days.assign(talk=counts.to_numpy()[at], loud=loud.to_numpy()[at]), counts, mentions, hours, words


def evaluate(path, folder=MARKET_DIR):
    days, counts, mentions, hours, words = prepare(path, folder)
    result = {"first": str(days.session.min().date()), "last": str(days.session.max().date()), "days": len(days), "stocks": int(days.ticker.nunique()),
              "mentions": len(mentions), "stocks_named": int(mentions.ticker.nunique()), "words_left_out": words, "days_named": float(days.talk.gt(0).mean()),
              "timeline": timeline(first_jumps(days, counts.index), counts, mentions, hours), "loud": judge(days), "stricter": stricter(days)}
    save_json(Path(folder) / "archive.json", result)
    return result
