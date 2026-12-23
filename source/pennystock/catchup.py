"""Recover study sessions the daily job missed, and retry tickers whose prices failed.

The daily job scans only the latest session, so a day the computer was off used to be
lost for good. Scores use bars up to each session and frozen rules, so a late scan sees
nothing it should not. Late rows are still kept apart from the prospective record: their
`observed_at` falls after the next open, and `calendar.logged_late` reads that.
"""
import json
import uuid
from pathlib import Path

import pandas as pd

from . import SCORE_VERSION
from .calendar import calendar, completed_session, sessions_between
from .discovery import read_registry
from .pipeline import HEALTHY, HISTORY, fetch_bars, observe, record_bars, utcnow, write_report
from .storage import read_csv, save_csv, save_json, upsert_observations, writer_lock


def approved_at(transitions, moment):
    """The approved universe as it stood at `moment`, replayed from the review log."""
    moment, state = pd.Timestamp(moment), {}
    for row in sorted(transitions, key=lambda r: pd.Timestamp(r["timestamp"])):
        if pd.Timestamp(row["timestamp"]) <= moment:
            state[row["ticker"]] = row["new_state"]
    return sorted(t for t, s in state.items() if s == "approved")


def find_gaps(workspace, through):
    """{session: tickers} without a usable scan, plus universes rebuilt for sessions never scanned."""
    study = json.loads((Path(workspace) / "study.json").read_text(encoding="utf-8"))
    schedule = calendar().schedule(start_date=study["started_session"], end_date=through)
    registry = read_registry(workspace)
    snapshots = {r["session"]: r["tickers"] for r in registry["universe_snapshots"]}
    observations = read_csv(Path(workspace) / "observations.csv")
    healthy, seen = set(), set()
    if not observations.empty:
        rows = observations[observations.score_version.eq(SCORE_VERSION)]
        seen = set(rows.session.astype(str))
        rows = rows[rows.scan_status.isin(HEALTHY)]
        healthy = set(zip(rows.ticker, rows.session.astype(str)))
    gaps, rebuilt = {}, {}
    for session, close in schedule.market_close.items():
        day = str(session.date())
        if day == str(pd.Timestamp(through).date()):
            continue  # Today's scan has just run; a failed ticker is retried tomorrow.
        tickers = snapshots.get(day)
        if tickers is None:
            tickers = rebuilt[day] = approved_at(registry["transitions"], close)
        missing = [t for t in tickers if (t, day) not in healthy]
        if missing:
            gaps[day] = missing
    return gaps, rebuilt, seen


def catch_up(workspace, through=None, prices_dir=None, fetch=fetch_bars):
    """Fill gaps up to, but not including, `through`. Successful rows are never replaced."""
    workspace, day = Path(workspace).resolve(), completed_session(through)
    gaps, rebuilt, seen = find_gaps(workspace, day)
    if not gaps:
        return {"state": "complete", "recovered": 0, "alerts": 0, "sessions": [], "still_missing": 0}
    bars, errors = {}, {}
    first = pd.Timestamp(min(gaps)) - HISTORY
    for ticker in sorted({t for tickers in gaps.values() for t in tickers}):
        try:
            bars[ticker] = fetch(ticker, first, day + pd.Timedelta(days=1), prices_dir)
        except Exception as exc:  # noqa: BLE001 - one bad ticker must not stop the rest
            errors[ticker] = f"{type(exc).__name__}: {exc}"
    attempt = f"{day.date()}_catchup_{uuid.uuid4().hex[:12]}"
    rows = []
    for session, tickers in gaps.items():
        when = pd.Timestamp(session)
        grid = sessions_between(when - HISTORY, when)
        for ticker in tickers:
            row = {"ticker": ticker, "tier": "approved", "session": session, "alert_date": session,
                   "score_version": SCORE_VERSION, "attempt_id": attempt, "observed_at": utcnow(),
                   "source": "offline" if prices_dir else "yfinance"}
            try:
                if ticker in errors:
                    raise ValueError(errors[ticker])
                row |= observe(bars[ticker].loc[:when], when, grid)
            except Exception as exc:  # noqa: BLE001 - recorded on the row
                row |= {"scan_status": "fetch_failed", "error": f"{type(exc).__name__}: {exc}"}
            # Keep a failure only when it is the first record of that session. Otherwise a
            # delisted ticker would add the same failed row every day.
            if row["scan_status"] in HEALTHY or session not in seen:
                rows.append(row)
    recovered = [r for r in rows if r["scan_status"] in HEALTHY]
    missing = sum(map(len, gaps.values())) - len(recovered)
    if rows:
        with writer_lock(workspace):
            folder = workspace / "attempts" / attempt
            for ticker in {r["ticker"] for r in recovered}:
                record_bars(folder / "bars" / f"{ticker}.csv", bars[ticker])
            save_csv(folder / "observations.csv", pd.DataFrame(rows))
            save_json(folder / "manifest.json", {
                "kind": "catch_up", "attempt_id": attempt, "through": str(day.date()), "finished_at": utcnow(),
                "score_version": SCORE_VERSION, "sessions": sorted({r["session"] for r in rows}),
                "recovered": len(recovered), "still_missing": missing})
            save_csv(workspace / "observations.csv",
                     upsert_observations(read_csv(workspace / "observations.csv"), pd.DataFrame(rows)))
            if rebuilt:
                registry = read_registry(workspace)
                have = {r["session"] for r in registry["universe_snapshots"]}
                registry["universe_snapshots"] += [
                    {"session": s, "captured_at": utcnow(), "tickers": t, "reconstructed": True}
                    for s, t in rebuilt.items() if s not in have]
                registry["universe_snapshots"].sort(key=lambda r: r["session"])
                save_json(workspace / "candidates.json", registry)
            write_report(workspace)
    return {"state": "complete", "recovered": len(recovered), "still_missing": missing,
            "alerts": sum(r["scan_status"] == "alert" for r in recovered),
            "sessions": sorted({r["session"] for r in recovered})}
