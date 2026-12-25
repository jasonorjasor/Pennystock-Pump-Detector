"""Do people post about a penny stock before it jumps, or after?

A description, not a warning sign: it joins the saved Bluesky posts to daily prices and counts how many
different accounts posted in each stretch of time around a one-day jump. Accounts that repeat one template
are left out. A jump counts only if the stock had none in the 20 sessions before, and only where every post
from ten sessions before to two after was collected. Prices are daily, so a post made on the
jump day itself, early trading included, may have come before or after the move.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from ..storage import save_json
from ..tracker import DB_PATH, signals
from ..tracker.store import open_store
from . import MARKET_DIR

JUMP, APART, BEFORE, AFTER = .2, 20, 10, 2
EARLY = pd.Timedelta(hours=5.5)  # Trading starts at 4:00, this long before the market opens at 9:30.
STRETCHES = {"day_before": "The session before", "night_before": "The evening and night before",
             "early": "That morning, from 4:00 until the market opened", "trading": "While the market was open",
             "night_after": "The evening and night after", "day_after": "The next session's trading hours"}


def jumps(panel, tickers):
    """The first one-day rise of 20% or more in 20 sessions, for each stock."""
    grid = pd.DatetimeIndex(sorted(panel.session.unique()))
    rose = panel[panel.ticker.isin(tickers) & panel["return"].ge(JUMP)][["ticker", "session"]].sort_values(["ticker", "session"])
    place = pd.Series(grid.get_indexer(rose.session), index=rose.index)
    return rose[place.groupby(rose.ticker).diff().fillna(APART + 1) > APART].reset_index(drop=True)


def around(events, posts, attention, hours):
    """Different accounts in each stretch around each jump. `hours` holds each session's open and close."""
    daily, rows = attention.set_index(["ticker", "session"]).authors, []
    for ticker, session in events.itertuples(index=False):
        i = hours.index.get_loc(session)
        near = hours.iloc[max(i - BEFORE, 0):i + AFTER + 1]
        counts = daily.reindex([(ticker, s) for s in near.index])
        if len(near) < BEFORE + AFTER + 1 or counts.isna().any():
            continue
        (o, c), (o1, c1), (_, c0), (_, c00) = (hours.iloc[k] for k in (i, i + 1, i - 1, i - 2))
        mine = posts[posts.ticker.eq(ticker)]
        ends = {"day_before": (c00, c0), "night_before": (c0, o - EARLY), "early": (o - EARLY, o), "trading": (o, c), "night_after": (c, o1), "day_after": (o1, c1)}
        rows.append({"ticker": ticker, "session": session, "usual": float(counts.iloc[:BEFORE - 1].mean()),
                     **{k: mine[mine.posted_at.gt(a) & mine.posted_at.le(b)].author.nunique() for k, (a, b) in ends.items()}})
    return pd.DataFrame(rows, columns=["ticker", "session", "usual", *STRETCHES])


def summarize(table, draws=10_000):
    """Mean accounts per stretch, with a 95% interval for the difference between after and before, resampling stocks."""
    late = table.assign(gap=table.night_after + table.day_after - table.day_before - table.night_before)
    sums = late.groupby("ticker").gap.agg(["sum", "size"]).to_numpy(float)
    drawn = sums[np.random.default_rng(0).integers(0, len(sums), (draws, len(sums)))].sum(1)
    return {"jumps": len(table), "stocks": int(table.ticker.nunique()), "usual_a_day": float(table.usual.mean()),
            "accounts": {k: float(table[k].mean()) for k in STRETCHES},
            "jumps_with_a_post": {k: float(table[k].gt(0).mean()) for k in STRETCHES},
            "after_minus_before": {"gap": float(late.gap.mean()), "ci": np.quantile(drawn[:, 0] / drawn[:, 1], [.025, .975]).tolist()}}


def evaluate(folder=MARKET_DIR, database=DB_PATH):
    from ..calendar import calendar
    folder = Path(folder)
    panel = pd.read_parquet(folder / "panel.parquet", columns=["session", "ticker", "return"])
    first, last = panel.session.min().date(), panel.session.max().date()
    with open_store(database) as store:
        posts = signals.load_posts(store)
        machines = signals.automated_authors(posts)
        attention = signals.daily_attention(store, first, last, exclude=machines)
    hours = calendar().schedule(start_date=first, end_date=last)[["market_open", "market_close"]]
    for frame in (panel, attention):
        frame["session"] = pd.to_datetime(frame.session).dt.tz_localize(None).astype("datetime64[ns]")
    hours.index = pd.DatetimeIndex(hours.index).tz_localize(None).astype("datetime64[ns]")
    table = around(jumps(panel, attention.ticker.unique()), posts[~posts.author.isin(machines)], attention, hours)
    result = {"through": str(last), "source": "Bluesky", "jump": JUMP} | summarize(table)
    save_json(folder / "talk.json", result)
    return result
