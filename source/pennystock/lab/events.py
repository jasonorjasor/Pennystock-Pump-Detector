"""Apply the frozen alert rule and the frozen outcome rule to the whole market.

Everything is a sessions-by-tickers matrix, so three million ticker-days take seconds.
Tests hold both rules equal to `core.calculate_pump_score` and `core.outcome_from_bars`.
"""
import numpy as np
import pandas as pd

from .. import THRESHOLD
from ..calendar import sessions_between
from ..core import OHLCV, RULES

# The discovery screen's own limits: at most $5, and $250,000 traded on a typical day.
MAX_PRICE, MIN_DOLLAR_VOLUME = 5.0, 250_000
HOLD = 10


PRICES = ["Open", "High", "Low", "Close"]


def repair(long):
    """Fix or cut reverse splits the provider mishandled in its adjusted history.

    A missed 1-for-50 split looks like a 4,900% overnight gain. Real squeezes arrive with a
    volume surge, but a missed split arrives with volume falling, so that is the test. When a
    recorded split explains the jump, earlier bars are rescaled. When none does, the history
    is cut there: earlier bars become `TICKER~1`, so no return is ever measured across it.
    A split applied to the wrong side of its date looks like a 99% loss and is cut as well.
    Also adds `traded`, the price on the tape that day: later splits are undone, because
    adjusted history hides that an $8 stock was at $0.40 before its 1-for-20 reverse split.
    """
    long = long.sort_values(["ticker", "date"], ignore_index=True)
    codes, names = pd.factorize(long.ticker)
    starts = np.searchsorted(codes, np.arange(len(names) + 1))
    opened, close, volume = (long[c].to_numpy(float) for c in ("Open", "Close", "Volume"))
    split = long["Stock Splits"].fillna(0).to_numpy(float)
    previous = np.r_[np.nan, close[:-1]]
    previous[starts[:-1]] = np.nan
    with np.errstate(divide="ignore", invalid="ignore"):
        gap = opened / previous
    scale, cuts, fixed = np.ones(len(long)), [], 0
    for at in np.flatnonzero(gap > 3)[::-1]:
        first, end = starts[codes[at]], starts[codes[at] + 1]
        before = volume[max(first, at - 10):at]
        if len(before) < 3 or volume[at] >= np.median(before):
            continue
        later = split[at:end]
        later = later[(later > 0) & (later < 1)]
        miss = np.abs(np.log(gap[at] * later))
        if len(miss) and miss.min() < np.log(2):
            scale[first:at] /= later[miss.argmin()]
            fixed += 1
        else:
            cuts.append(at)
    wrong_side = np.flatnonzero((split > 0) & (split < 1) & (gap < 1 / 3) & (gap < 2 * split))
    cuts += list(wrong_side)
    label = long.ticker.to_numpy(object).copy()
    for at in sorted(cuts):
        first = starts[codes[at]]
        label[first:at] = label[first:at] + "~1"
    # Product of the splits after each day, within a ticker.
    logs = np.log(np.where(split > 0, split, 1.0))
    total = np.cumsum(logs)
    after = np.exp(total[starts[codes + 1] - 1] - total)
    for field in PRICES:
        long[field] = long[field].to_numpy(float) * scale
    long["Volume"] = volume / scale
    long["traded"] = long.Close * after
    long["ticker"] = label
    return long, {"breaks": fixed + len(cuts), "rescaled": fixed, "cut": len(cuts)}


def matrices(long):
    """{field: sessions x tickers}, on the exchange calendar so a missing bar stays missing."""
    grid = sessions_between(long.date.min(), long.date.max())
    column, names = pd.factorize(long.ticker)
    row = grid.get_indexer(long.date)
    keep = row >= 0
    row, column = row[keep], column[keep]
    values = {f: long[f].to_numpy(float)[keep] for f in [*OHLCV, "Stock Splits", "traded"]}
    o, h, lo, c, v = (values[f] for f in OHLCV)
    ok = (o > 0) & (h > 0) & (lo > 0) & (c > 0) & (v > 0) & (h >= np.maximum(np.maximum(o, c), lo)) & (lo <= np.minimum(o, c))
    wide = {}
    for field, value in values.items():
        table = np.full((len(grid), len(names)), np.nan)
        table[row, column] = np.where(ok, value, np.nan) if field in OHLCV else value
        wide[field] = pd.DataFrame(table, index=grid, columns=names)
    return wide | {"valid": wide["Close"].notna()}


def score(m):
    """The frozen activity score: same baselines, cutoffs and points as core."""
    volume, close = m["Volume"], m["Close"]
    prior = volume.shift(1).rolling(20)
    mean = prior.mean()
    f = {"vol_z": (volume - mean) / (prior.std() + 1e-9), "vol_ratio": volume / (mean + 1e-9),
         "vol_trend": volume.rolling(5).mean() / (mean + 1e-9), "return": close.pct_change(fill_method=None)}
    past = f["return"].shift(1).rolling(20)
    f["price_z"] = (f["return"] - past.mean()) / (past.std() + 1e-9)
    f["gap_up"] = m["Open"] / close.shift(1) - 1
    f["volatility"] = (m["High"] - m["Low"]) / close
    eligible = m["valid"] & f["return"].abs().le(5)
    for value in f.values():
        eligible &= value.notna()
    points = sum((f[feature].gt(cutoff) & eligible).astype(int) * worth for _, feature, cutoff, worth in RULES)
    points += (f["vol_trend"].gt(1.2) & f["return"].gt(.1) & eligible).astype(int) * 10
    points += (f["price_z"].gt(2.5) & f["vol_ratio"].gt(2) & eligible).astype(int) * 10
    return f, eligible, points


def outcomes(close):
    """The frozen ten-session rule. Unknown unless all eleven closes exist."""
    entry = close
    ahead = {n: close.shift(-n) / entry - 1 for n in range(HOLD + 1)}
    known = pd.DataFrame(True, index=close.index, columns=close.columns)
    worst = pd.DataFrame(np.inf, index=close.index, columns=close.columns)
    for value in ahead.values():
        known &= value.notna()
        worst = np.minimum(worst, value)
    r1, r5, r10 = ahead[1], ahead[5], ahead[10]
    sharp = r1.lt(-.10) | r5.lt(-.15) | r10.lt(-.20) | worst.lt(-.25) | (r5.gt(.05) & r10.lt(-.05))
    return known, sharp, r10


def panel(long, max_price=MAX_PRICE, min_dollar_volume=MIN_DOLLAR_VOLUME):
    """One row per eligible low-priced ticker-day, with what was known then and what followed."""
    long, repairs = repair(long)
    # A ticker that never traded at or below the limit cannot contribute a row.
    long = long[long.ticker.isin(long.ticker[long.traded <= max_price].unique())]
    m = matrices(long)
    close, price = m["Close"], m["traded"]
    f, eligible, points = score(m)
    dollars = (close * m["Volume"]).shift(1).rolling(20).median()
    known, sharp, r10 = outcomes(close)
    daily = f["return"]
    flagged = (points > THRESHOLD).astype(float)
    reverse = m["Stock Splits"].gt(0) & m["Stock Splits"].lt(1)
    spread = m["High"] - m["Low"]
    columns = {
        "price": price, "dollar_volume": dollars, "score": points, **f,
        "prior_volatility": daily.shift(1).rolling(20).std(), "return_5d": close.shift(1) / close.shift(6) - 1,
        "return_20d": close.shift(1) / close.shift(21) - 1,
        "close_location": ((close - m["Low"]) / spread.where(spread > 0)).fillna(.5),
        "recent_alerts": flagged.shift(1).rolling(20, min_periods=1).sum(),
        "recent_reverse_split": reverse.astype(float).rolling(60, min_periods=1).max(),
        "known": known, "reversal": sharp, "return_10d": r10,
        # A close-based alert can be acted on at the next open at the earliest.
        "next_open": m["Open"].shift(-1), "exit_close": close.shift(-HOLD), "close": close,
    }
    keep = (eligible & price.le(max_price) & dollars.ge(min_dollar_volume)).to_numpy()
    at, column = np.nonzero(keep)
    out = pd.DataFrame({"session": close.index[at], "ticker": close.columns[column]})
    for name, value in columns.items():
        out[name] = value.to_numpy()[at, column]
    out["alert"] = out.score > THRESHOLD
    out["series"] = out.ticker
    out["ticker"] = out.ticker.str.split("~").str[0]
    out.attrs["repairs"] = repairs
    return out.sort_values(["session", "ticker"], ignore_index=True), m
