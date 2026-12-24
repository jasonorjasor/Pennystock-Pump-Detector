"""What followed when a penny stock doubled in six days: the page's big line, and its pretend trades.

Each stock counts once, on the first day it had doubled. The line shows the middle stock on each
day, so it may be shared. The trades hold single stocks' prices, which come from Yahoo and may not.
"""
import json

import numpy as np
import pandas as pd

from .lab import events, market
from .storage import ROOT, atomic_text

TRADES = ROOT / "runs" / "ratings" / "trades.json"
BEFORE, AFTER, HOLD = 30, 20, 10  # Sessions drawn before and after the doubling, and held in a pretend trade.
SHOWN = 15  # Sessions before the doubling in a pretend trade.
BUYS, RUNS = 5, 20_000


def first_doublings(days, run_up):
    """The first tested day on which each stock had doubled in six sessions."""
    return days[run_up >= 1].sort_values(["session", "ticker"]).groupby("ticker").head(1).reset_index(drop=True)


def paths(first, closes):
    """Closes around each doubling, with that day's close as 1. Days without a price stay empty."""
    at = closes.index.get_indexer(first.session)
    around = np.arange(-BEFORE, AFTER + 1)
    wanted = at[:, None] + around
    inside = (wanted >= 0) & (wanted < len(closes))
    values = closes.to_numpy()[np.where(inside, wanted, 0), closes.columns.get_indexer(first.series)[:, None]]
    found = pd.DataFrame(np.where(inside, values, np.nan), columns=around)
    return found.div(found[0], axis=0)


def summary(around):
    """The middle stock on each day, and how often a run of pretend trades lost money."""
    kept = around[HOLD].to_numpy()
    rng = np.random.default_rng(0)
    runs = np.array([rng.choice(kept, BUYS, replace=False).mean() for _ in range(RUNS)])
    return {"stocks": len(around), "fewest": int(around.notna().sum().min()), "before": BEFORE, "hold": HOLD,
            "path": around.median().round(4).tolist(), "lower": round(float((kept < 1).mean()), 4),
            "buys": BUYS, "runs_lost": round(float((runs < 1).mean()), 4)}


def trades(first, around):
    """Every doubling as something to pretend to buy."""
    shown = around.loc[:, -SHOWN:HOLD].round(4)
    return {"before": SHOWN, "trades": [{"ticker": t, "session": str(s.date()), "path": [None if np.isnan(v) else v for v in row]}
                                        for t, s, row in zip(first.ticker, first.session, shown.to_numpy().tolist())]}


def build(days, run_up, folder, path=TRADES):
    """Save the pretend trades and return the part that may be shared."""
    first = first_doublings(days, run_up)
    long = market.load(folder)
    long, _ = events.repair(long[long.ticker.isin(first.ticker)])
    around = paths(first, events.matrices(long)["Close"])
    if not np.allclose(around[HOLD] - 1, first.return_10d, atol=1e-6):
        raise ValueError("The prices around a doubling do not match the tested results.")
    atomic_text(path, json.dumps(trades(first, around), separators=(",", ":"), allow_nan=False))
    return summary(around)
