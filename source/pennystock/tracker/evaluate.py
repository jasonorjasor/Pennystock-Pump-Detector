"""Two questions about the recorded alerts. Reads the study workspace; never writes to it.

1. Is a sharp reversal more likely after an alert than after an ordinary day?
2. Does social attention rise before an alert, or only once the price has moved?
"""
from pathlib import Path

import numpy as np
import pandas as pd

from ..calendar import logged_late, sessions_between
from ..core import calculate_pump_score, normalize_bars, valid_bars
from ..pipeline import HEALTHY
from ..storage import read_csv

EVENT_WINDOW = range(-10, 11)
REFERENCE = range(-30, -10)
PHASES = {"before": range(-5, 0), "alert_day": range(1), "after": range(1, 6)}
DRAWS = 5000


def study_days(workspace, start):
    """Scanned ticker-sessions with a usable bar, from the study's first session on."""
    observations = read_csv(Path(workspace) / "observations.csv")
    keep = observations.scan_status.isin(HEALTHY) & observations.session.astype(str).ge(start)
    days = observations[keep].assign(alert=lambda d: d.scan_status.eq("alert"))
    return days.assign(late=logged_late(days.session, days.observed_at))


def record_quality(days, start, end):
    """How much of the study was scanned before the next open, and how much was recovered later."""
    expected = sessions_between(start, end)
    on_time = pd.DatetimeIndex(days.session[~days.late].unique())
    missing = expected.difference(on_time)
    return {"expected": len(expected), "on_time": len(expected) - len(missing), "missed": len(missing),
            "missed_fridays": int((missing.weekday == 4).sum()),
            "recovered": int(missing.isin(pd.DatetimeIndex(days.session.unique())).sum()),
            "alerts": int((days.alert & ~days.late).sum()), "late_alerts": int((days.alert & days.late).sum())}


def archived_bars(workspace):
    """The best bars from the last day the study archived each ticker.

    One day can hold several fetches, and the provider sometimes returns the newest session
    without a price. The copy that reaches furthest with valid prices wins, then the longest.
    """
    newest = {}
    for path in (Path(workspace) / "attempts").glob("*/bars/*.csv"):
        attempt = path.parent.parent.name
        if attempt.startswith("track_"):
            continue
        # Attempt folders start with the session date.
        day, (best, paths) = attempt[:10], newest.get(path.stem, ("", []))
        if day > best:
            newest[path.stem] = (day, [path])
        elif day == best:
            paths.append(path)

    def reach(bars):
        usable = bars.index[valid_bars(bars)]
        return (usable[-1] if len(usable) else pd.Timestamp.min, len(usable))
    return {ticker: max((normalize_bars(pd.read_csv(p)) for p in sorted(paths)), key=reach) for ticker, (_, paths) in newest.items()}


def day_outcomes(days, bars):
    """The study's frozen outcome rule for every scanned day, alert or not.

    Vectorized for speed. A test holds it equal to core.outcome_from_bars, which stays
    the definition.
    """
    columns = ["ticker", "session", "alert", "reversal", "return_10d"]
    if days.empty:
        return pd.DataFrame(columns=columns)
    grid = sessions_between(days.session.min(), pd.Timestamp(days.session.max()) + pd.Timedelta(days=45))
    frames = []
    for ticker, group in days.groupby("ticker"):
        if ticker not in bars or bars[ticker].empty:
            continue
        frame = bars[ticker].reindex(grid)
        usable = valid_bars(frame).to_numpy()
        close = np.where(usable, frame.Close.to_numpy(float), np.nan)
        at = grid.get_indexer(pd.DatetimeIndex(group.session))
        window = close[at[:, None] + np.arange(11)]
        returns = window / window[:, :1] - 1
        r1, r5, r10 = returns[:, 1], returns[:, 5], returns[:, 10]
        with np.errstate(invalid="ignore"):
            sharp = ((r1 < -.10) | (r5 < -.15) | (r10 < -.20) | (returns.min(1) < -.25)
                     | ((r5 > .05) & (r10 < -.05)))
        done = ~np.isnan(window).any(1)
        frames.append(pd.DataFrame({"ticker": ticker, "session": group.session.to_numpy(), "alert": group.alert.to_numpy(),
                                    "reversal": sharp, "return_10d": r10})[done])
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=columns)


def cluster_interval(numerators, denominators, draws=DRAWS, seed=0):
    """95% interval for sum(num[0])/sum(den[0]) - sum(num[1])/sum(den[1]), resampling whole tickers."""
    numerators, denominators = np.asarray(numerators, float), np.asarray(denominators, float)
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, numerators.shape[1], (draws, numerators.shape[1]))
    with np.errstate(invalid="ignore", divide="ignore"):
        rates = numerators[:, pick].sum(2) / denominators[:, pick].sum(2)
    low, high = np.nanpercentile(rates[0] - rates[1], [2.5, 97.5])
    return float(low), float(high)


def base_rate(outcomes):
    table = outcomes.groupby(["ticker", "alert"]).reversal.agg(["sum", "size"]).unstack(fill_value=0)
    if not {True, False} <= set(outcomes.alert):
        return None
    hits = [table[("sum", flag)].to_numpy() for flag in (True, False)]
    totals = [table[("size", flag)].to_numpy() for flag in (True, False)]
    low, high = cluster_interval(hits, totals)
    alert, ordinary = (h.sum() / n.sum() for h, n in zip(hits, totals))
    return {"alert_rate": float(alert), "alert_n": int(totals[0].sum()), "ordinary_rate": float(ordinary),
            "ordinary_n": int(totals[1].sum()), "difference": float(alert - ordinary), "ci": [low, high],
            "tickers": len(table),
            "alert_median_return": float(outcomes[outcomes.alert].return_10d.median()),
            "ordinary_median_return": float(outcomes[~outcomes.alert].return_10d.median())}


def first_alerts(days, bars, quiet=10):
    """Recorded alerts with no price signal for that ticker in the previous ten sessions.

    Signals are recomputed from archived bars. Many tickers joined the study because
    they had just spiked, and those earlier spikes are not in the alert log.
    """
    rows = []
    for ticker, group in days[days.alert].sort_values("session").groupby("ticker"):
        if ticker not in bars:
            continue
        flags = calculate_pump_score(bars[ticker]).flag
        for session in group.session:
            before = flags[flags.index < pd.Timestamp(session)].tail(quiet)
            if len(before) == quiet and not before.any():
                rows.append((ticker, session))
    return rows


def event_study(attention, events):
    """Average authors per session around each event, against that ticker's own reference window."""
    wide = attention.pivot(index="session", columns="ticker", values="authors").sort_index()
    paths, reference, tickers = [], [], []
    for ticker, session in events:
        if ticker not in wide or pd.Timestamp(session) not in wide.index:
            continue
        at, series = wide.index.get_loc(pd.Timestamp(session)), wide[ticker].to_numpy()
        if at + REFERENCE[0] < 0:
            continue
        base = series[[at + k for k in REFERENCE]]
        path = np.array([series[at + k] if at + k < len(series) else np.nan for k in EVENT_WINDOW])
        # Every event needs a collected reference window and full coverage up to the alert day.
        if np.isnan(base).any() or np.isnan(path[:11]).any():
            continue
        paths.append(path)
        reference.append(base.mean())
        tickers.append(ticker)
    if not paths:
        return None
    paths, reference = np.array(paths), np.array(reference)
    names = sorted(set(tickers))
    member = np.array([[t == name for t in tickers] for name in names], float)
    pick = np.random.default_rng(0).integers(0, len(names), (DRAWS, len(names)))
    weights = member[pick].sum(1)

    def lift(offsets):
        """Mean authors in these sessions minus the reference mean, event-weighted."""
        block = paths[:, [k - EVENT_WINDOW[0] for k in offsets]]
        usable = ~np.isnan(block).all(1)
        values = np.where(usable, np.nanmean(np.where(usable[:, None], block, 0), 1) - reference, 0)
        draws = (weights @ values) / np.maximum(weights @ usable.astype(float), 1e-9)
        return {"events": int(usable.sum()), "authors": float((values + reference * usable).sum() / usable.sum()),
                "lift": float(values.sum() / usable.sum()), "ci": [float(x) for x in np.percentile(draws, [2.5, 97.5])]}

    return {"events": len(paths), "tickers": len(names), "reference": float(reference.mean()),
            "path": [{"offset": k} | lift([k]) for k in EVENT_WINDOW],
            "phases": {name: lift(offsets) for name, offsets in PHASES.items()}}
