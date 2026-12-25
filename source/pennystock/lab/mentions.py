"""Does a burst of Reddit talk warn of a sharp fall, and does it come before or after the price moves?

Written and committed before any mention count was bought or seen, on 2026-12-24.

Data: daily Reddit mention counts from AltIndex, for 100 stocks drawn at random from those with at least
150 rated days. They are kept on this computer and never published. AltIndex names r/wallstreetbets,
r/stocks and r/investing as sources. Whether it covers r/pennystocks is not known.

The sign: a loud day. Since the last session, one full day had so many mentions that it would be a
one-in-a-hundred day for that stock (`surprise` of 2 or more against the 20 sessions before). It uses only
days that ended before the session itself, because a count dated today may hold posts made after the close.

The pass mark is the one in `filings.py`, for one sign, so its intervals are 95% wide. On days with no price
sign, sharp falls must follow at least 1.3 times as often, more often in every half-year, on at least 30
stocks in each, and stay above zero against days with similar swings and a similar model estimate. Too few
stocks is reported as no answer, not as a failure. A sign that fails is not tried again another way.

Described, not judged: when people talk. For each first 20% one-day jump in 20 sessions, mentions are
counted from ten days before to ten days after, against each stock's own usual level 30 to 11 days before.
And for each first loud day in 20 sessions: what the price had done before, and did in the ten sessions after.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..storage import save_json
from ..tracker.signals import surprise
from . import MARKET_DIR, filings

STOCKS, FEWEST_DAYS, SEED = 100, 150, 20261224
FIRST, LAST = "2025-05-20", "2026-12-22"
LOUD, BASE, JUMP, QUIET = 2.0, 20, .2, 20
WIDE = {"quantiles": (.025, .975), "draws": 10_000}


def sample(folder=MARKET_DIR):
    """The stocks to buy counts for, in the order to buy them. Nothing about their outcomes is used."""
    panel = pd.read_parquet(Path(folder) / "panel.parquet", columns=["session", "ticker", "known"])
    rated = panel[panel.known & panel.session.ge("2025-07-01") & ~panel.ticker.str.contains("~")].groupby("ticker").size()
    names = sorted(rated.index[rated >= FEWEST_DAYS])
    return [names[i] for i in np.random.default_rng(SEED).permutation(len(names))[:STOCKS]]


def load(folder=MARKET_DIR):
    """Mentions with one row a day and one column a stock. A stock without any count is left out, not read as silent."""
    found = json.loads((Path(folder) / "mentions.json").read_text(encoding="utf-8"))
    days = pd.date_range(FIRST, LAST)
    return pd.DataFrame({t: pd.Series(c, dtype=float).rename(pd.Timestamp).reindex(days).fillna(0) for t, c in found.items() if c})


def attach(days, counts):
    """Add `loud`: a loud day since the session before, known before this one opened."""
    sessions = pd.DatetimeIndex(sorted(days.session.unique()))
    parts = []
    for ticker in counts:
        # The loudest full day from the last session's date up to yesterday.
        most = np.array([counts[ticker].loc[before:day - pd.Timedelta(days=1)].max() for before, day in zip(sessions[:-1], sessions[1:])])
        score = [surprise(most[i], most[i - BASE:i]) if i >= BASE else np.nan for i in range(len(most))]
        parts.append(pd.DataFrame({"session": sessions[1:], "ticker": ticker, "talk": most, "surprise": score}))
    out = days.merge(pd.concat(parts), on=["session", "ticker"], how="inner")
    out = out[out.surprise.notna()].reset_index(drop=True)
    return out.assign(loud=out.surprise >= LOUD)


def _first(days, flag):
    """Rows where `flag` is set and was not on any of the stock's 20 rows before."""
    days = days.sort_values(["ticker", "session"])
    earlier = days.groupby("ticker")[flag].transform(lambda x: x.astype(float).shift().rolling(QUIET, min_periods=1).max()).fillna(0)
    return days[days[flag] & earlier.eq(0)]


def _interval(values, tickers, seed=0):
    """Mean of `values` and its 95% interval, resampling whole stocks."""
    table = pd.DataFrame({"v": np.asarray(values, float), "t": np.asarray(tickers)}).dropna().groupby("t").v.agg(["sum", "size"]).to_numpy()
    drawn = table[np.random.default_rng(seed).integers(0, len(table), (WIDE["draws"], len(table)))].sum(1)
    return {"mean": float(table[:, 0].sum() / table[:, 1].sum()), "ci": np.quantile(drawn[:, 0] / drawn[:, 1], WIDE["quantiles"]).tolist()}


def timeline(days, counts):
    """Mentions on each day around a stock's jump."""
    jumps = _first(days.assign(jump=days["return"] >= JUMP), "jump")
    jumps = jumps[jumps.session.between(counts.index[30], counts.index[-11])]
    around = np.array([counts[t].to_numpy()[(at := counts.index.get_loc(s)) - 30:at + 11] for t, s in zip(jumps.ticker, jumps.session)])
    usual, near = around[:, :20].mean(1), around[:, 20:]
    talked = near.sum(1) > 0
    peak = near[talked].argmax(1) - 10
    return {"jumps": len(jumps), "stocks": int(jumps.ticker.nunique()), "usual": float(usual.mean()), "by_day": {str(d): float(near[:, d + 10].mean()) for d in range(-10, 11)},
            "five_days_before": _interval(near[:, 5:10].mean(1) - usual, jumps.ticker), "on_the_day": _interval(near[:, 10] - usual, jumps.ticker),
            "talked_about": int(talked.sum()), "loudest": {"before": float((peak < 0).mean()), "same_day": float((peak == 0).mean()), "after": float((peak > 0).mean())}}


def evaluate(folder=MARKET_DIR):
    from ..check import steps
    folder, counts = Path(folder), load(folder)
    panel, estimates = pd.read_parquet(folder / "panel.parquet"), pd.read_parquet(folder / "predictions.parquet", columns=["session", "ticker", "boosted"])
    panel = panel[panel.known & panel.ticker.isin(counts.columns)]
    days = panel.merge(estimates, on=["session", "ticker"], validate="one_to_one")
    days["quiet"] = np.logical_and.reduce([reached == 0 for reached in steps(days).values()])
    days = attach(days, counts)
    loud = _first(days, "loud")
    result = {"first": str(days.session.min().date()), "last": str(days.session.max().date()), "days": len(days), "stocks": int(days.ticker.nunique()),
              "silent_stocks": int(counts.sum().eq(0).sum()), "mentions_a_day": float(counts.to_numpy().mean()), "sign": filings.judge(days, "loud", WIDE),
              "all_like_model": filings._matched(days, "loud", "boosted", WIDE), "timeline": timeline(panel, counts),
              "first_loud_days": {"days": len(loud), "stocks": int(loud.ticker.nunique()), "up_20_already": float((loud["return_5d"] >= JUMP).mean()),
                                  "median_after": float(loud.return_10d.median()), "lower_after": float(loud.return_10d.lt(0).mean()), "others_lower_after": float(days[~days.loud].return_10d.lt(0).mean())}}
    save_json(folder / "mentions_result.json", result)
    return result
