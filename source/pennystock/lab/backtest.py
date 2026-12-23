"""What trading the alerts would have done, after costs. Research only, not a strategy to use.

An alert exists only after the close, so the earliest fill is the next open. One position per
ticker at a time. Each session's new positions share a tenth of equity, at most 2% per name.
A stock that stops trading is closed at its last price.
"""
import numpy as np
import pandas as pd

from .events import HOLD

SLEEVE, NAME_CAP = 1 / HOLD, .02
SIDES = {"buy": 1, "short": -1}


def trades(panel, matrices):
    """One row per position: the entry open and the ten closes that follow."""
    close = matrices["Close"].ffill(limit=HOLD).to_numpy()
    opens = matrices["Open"].to_numpy()
    at = {s: i for i, s in enumerate(matrices["Close"].index)}
    column = {t: i for i, t in enumerate(matrices["Close"].columns)}
    rows, busy = [], {}
    for alert in panel[panel.alert].sort_values(["session", "ticker"]).itertuples():
        i, j = at[alert.session], column[alert.series]
        if i <= busy.get(alert.ticker, -1) or i + HOLD >= len(close):
            continue
        entry, path = opens[i + 1, j], close[i + 1:i + HOLD + 1, j]
        if not entry > 0 or np.isnan(path).any():
            continue
        busy[alert.ticker] = i + HOLD
        rows.append((alert.session, alert.ticker, i + 1, entry, *(path / entry - 1)))
    return pd.DataFrame(rows, columns=["session", "ticker", "entry_at", "entry", *range(1, HOLD + 1)])


def net(book, side, cost, borrow=0.0):
    """Return per position on its notional. `cost` is per side; `borrow` is a yearly rate."""
    gross = SIDES[side] * book[HOLD]
    return gross - cost * (2 + book[HOLD]) - (borrow * HOLD / 252 if side == "short" else 0)


def equity(book, sessions, side, cost, borrow=0.0):
    """Daily marked equity, starting from 1."""
    paths = book[list(range(1, HOLD + 1))].to_numpy()
    steps = np.diff(np.c_[np.zeros(len(paths)), paths], axis=1) * SIDES[side]
    if side == "short":
        steps -= borrow / 252
    steps[:, 0] -= cost
    steps[:, -1] -= cost * (1 + paths[:, -1])
    by_day = book.groupby("entry_at").indices
    value, curve, open_books = 1.0, np.ones(len(sessions)), []
    for day in range(len(sessions)):
        if day in by_day and value > 0:
            members = by_day[day]
            open_books.append((day, members, value * min(SLEEVE / len(members), NAME_CAP)))
        value += sum(size * steps[members, day - start].sum() for start, members, size in open_books)
        open_books = [b for b in open_books if day - b[0] < HOLD - 1]
        value = max(value, 0.0)
        curve[day] = value
    return pd.Series(curve, index=sessions)


def summary(curve):
    years = len(curve) / 252
    return {"total": float(curve.iloc[-1] - 1), "yearly": float(curve.iloc[-1] ** (1 / years) - 1) if curve.iloc[-1] > 0 else -1.0,
            "worst_drawdown": float((curve / curve.cummax() - 1).min())}


def backtest(panel, matrices, costs=(0.0, .005, .01, .02), borrows=(0.0, .5, 1.0, 3.0)):
    from .replicate import BLOCK, widest
    book = trades(panel, matrices)
    book["block"] = book.entry_at // BLOCK
    sessions = matrices["Close"].index[book.entry_at.min():]
    shifted = book.assign(entry_at=book.entry_at - book.entry_at.min())
    out = {"positions": len(book), "tickers": int(book.ticker.nunique()), "hold_sessions": HOLD,
           "first": str(sessions[0].date()), "last": str(sessions[-1].date()), "runs": []}
    for side in SIDES:
        for cost in costs:
            for borrow in borrows if side == "short" else (0.0,):
                book["net"] = net(book, side, cost, borrow)
                curve = equity(shifted, sessions, side, cost, borrow)
                out["runs"].append({"side": side, "cost": cost, "borrow": borrow, "mean": float(book.net.mean()),
                                    "mean_ci": widest(book, "net"), "median": float(book.net.median()),
                                    "win_rate": float(book.net.gt(0).mean()), "worst": float(book.net.min()), **summary(curve)})
    gross = -book[HOLD]
    out["short_break_even_cost"] = float(gross.mean() / (2 + book[HOLD].mean()))
    ordinary = panel[~panel.alert.astype(bool) & panel.next_open.gt(0) & panel.exit_close.gt(0)]
    out["ordinary_mean_return"] = float((ordinary.exit_close / ordinary.next_open - 1).mean()) if len(ordinary) else None
    top = book[HOLD].nlargest(max(1, len(book) // 100))
    out["largest_one_percent"] = {"count": len(top), "mean_return": float(top.mean()), "short_mean_without": float(-book[HOLD].drop(top.index).mean())}
    return out
