"""A forward test: a frozen model logs its picks before the next open, and nothing can be redone.

`freeze` trains once and writes the rules of the test. `log_picks` runs after each close and
refuses to write once the next session has opened. `settle` fills in outcomes ten sessions
later. `report` compares rankings and gives one verdict, on the first 60 finished sessions,
which is saved once and never recomputed. A session this computer missed can still be logged
from prices that `backup` stored elsewhere before the next open.
"""
import hashlib
import json
import platform
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .. import SCORE_VERSION, THRESHOLD
from ..calendar import calendar, completed_session, sessions_between
from ..core import OUTCOME_VERSION
from ..discovery import read_registry
from ..storage import DEFAULT_WORKSPACE, ROOT, atomic_text, read_csv, save_csv, save_json, writer_lock
from . import MARKET_DIR, events, market, model

FORWARD_DIR = ROOT / "runs" / "forward_v1"
TARGET, BLOCK = 60, 10
GRACE = 3  # Extra sessions to wait for a late or halted price before a session counts as finished.
HISTORY = pd.Timedelta(days=140)
DOWNLOAD_BELOW = 10.0  # Twice the price limit, so a stock that halves in a day is still seen.
MIN_COVERAGE = .9
NEEDED = 22  # Sessions of closes behind one day's features. A gap in any of them empties the ranking.
COMPARISONS = {"primary": ("boosted", "score"), "secondary": ("boosted", "volatility_only")}


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _rank_columns(rows, artifact):
    """The four rankings for a set of panel rows."""
    x = model.inputs(rows)
    clipped = x.clip(artifact["low"], artifact["high"], axis=1)
    out = rows[["session", "ticker", "price", "score", "alert"]].copy()
    out["volatility_only"] = x.prior_volatility
    for name, fitted in artifact["models"].items():
        out[name] = fitted.predict_proba(clipped)[:, 1]
    return out


def _probe():
    """Made-up price history that exercises every feature. Same numbers on every call."""
    rng, sessions, frames = np.random.default_rng(20261223), sessions_between("2026-01-02", "2026-06-30"), []
    for k in range(12):
        n = len(sessions)
        close = 2 * np.exp(np.cumsum(rng.normal(0, .06, n)))
        opened, volume = close * np.exp(rng.normal(0, .02, n)), rng.lognormal(13, .4, n)
        volume[rng.integers(25, n, 5)] *= 15
        frames.append(pd.DataFrame({"ticker": f"P{k:02d}", "date": sessions, "Open": opened, "High": np.maximum(opened, close) * 1.05,
                                    "Low": np.minimum(opened, close) * .95, "Close": close, "Volume": volume, "Stock Splits": 0.0}))
    rows, _ = events.panel(pd.concat(frames, ignore_index=True))
    return rows


def freeze(folder=FORWARD_DIR, market_folder=MARKET_DIR, make=model.models):
    """Train on every finished day so far and register the test. Can only happen once."""
    import joblib
    import sklearn
    folder = Path(folder)
    if (folder / "registration.json").exists():
        raise ValueError(f"{folder} already holds a frozen model; a new model needs a new folder")
    days = pd.read_parquet(Path(market_folder) / "panel.parquet")
    days = days[days.known]
    x, y = model.inputs(days), days.reversal.astype(int)
    artifact = {"low": x.quantile(.001), "high": x.quantile(.999)}
    clipped = x.clip(artifact["low"], artifact["high"], axis=1)
    artifact["models"] = {name: fitted.fit(clipped, y) for name, fitted in make().items()}
    artifact["probe"] = _rank_columns(_probe(), artifact)
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, folder / "model.joblib")
    save_json(folder / "registration.json", {
        "frozen_at": pd.Timestamp.now(tz="UTC").isoformat(), "model_sha256": _digest((folder / "model.joblib").read_bytes()),
        "trained_on": {"first": str(days.session.min().date()), "last": str(days.session.max().date()), "ticker_days": len(days)},
        "features": model.FEATURES, "score_version": SCORE_VERSION, "threshold": THRESHOLD, "outcome_version": OUTCOME_VERSION,
        "universe": f"Listed common stocks and ADRs at ${events.MAX_PRICE:.0f} or less, trading ${events.MIN_DOLLAR_VOLUME:,} on a typical day",
        "picks": "Each ranking picks as many stocks per session as there were alerts that session",
        "comparisons": {name: f"{a} minus {b}, share of picks that fell sharply" for name, (a, b) in COMPARISONS.items()},
        "verdict": f"On the first {TARGET} finished sessions. Confirmed if the 95% interval is above zero. Earlier numbers are provisional.",
        "interval": f"Paired difference, t interval over blocks of {BLOCK} logged sessions",
        "versions": {"python": platform.python_version(), "scikit-learn": sklearn.__version__, "pandas": pd.__version__, "numpy": np.__version__}})
    return registration(folder)


def registration(folder=FORWARD_DIR):
    return json.loads((Path(folder) / "registration.json").read_text(encoding="utf-8"))


def load(folder=FORWARD_DIR):
    """The frozen model, refused if the file, the feature code or the libraries now behave differently."""
    import joblib
    path = Path(folder) / "model.joblib"
    if _digest(path.read_bytes()) != registration(folder)["model_sha256"]:
        raise ValueError("The model file does not match its registration")
    artifact = joblib.load(path)
    now, then = _rank_columns(_probe(), artifact), artifact["probe"]
    numbers = ["price", "score", "volatility_only", *artifact["models"]]
    if len(now) != len(then) or not np.allclose(now[numbers], then[numbers], rtol=1e-6, equal_nan=True):
        raise ValueError("Features or predictions changed since the model was frozen")
    return artifact


def universe(workspace):
    """Listed common stocks last seen at or under $10, or too new for discovery to have priced."""
    state = read_registry(workspace)
    kinds = {r["symbol"]: r["security_type"] for r in state["identities"]}
    latest = pd.DataFrame(state["observations"])[["ticker", "as_of", "latest_price"]].sort_values("as_of").groupby("ticker").tail(1)
    latest = latest[latest.as_of.eq(latest.as_of.max())]
    wanted = latest[latest.latest_price.isna() | latest.latest_price.le(DOWNLOAD_BELOW)]
    return sorted(t for t in wanted.ticker if kinds.get(t) in market.COMMON)


def entries(folder=FORWARD_DIR):
    path = Path(folder) / "log.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def _seal(entry):
    return _digest(json.dumps({k: v for k, v in entry.items() if k != "seal"}, sort_keys=True).encode())


def verify(folder=FORWARD_DIR):
    """Each entry seals the one before it, so no logged session can be edited, dropped or added later."""
    previous = registration(folder)["model_sha256"]
    for entry in entries(folder):
        data = (Path(folder) / "sessions" / f"{entry['session']}.csv").read_bytes()
        if entry["previous"] != previous or entry["seal"] != _seal(entry) or entry["file_sha256"] != _digest(data):
            raise ValueError(f"The forward log was changed at session {entry['session']}")
        if entry.get("received_at", entry["logged_at"]) >= entry["next_open"]:
            raise ValueError(f"Session {entry['session']} was logged after the next open")
        previous = entry["seal"]
    return previous


def logged(folder=FORWARD_DIR):
    frames = [read_csv(Path(folder) / "sessions" / f"{e['session']}.csv") for e in entries(folder)]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def finished_on(session):
    """The session from which this one's outcomes are treated as complete."""
    return str(sessions_between(session, pd.Timestamp(session) + pd.Timedelta(days=45))[events.HOLD + GRACE].date())


def next_open(day):
    opens = calendar().schedule(start_date=day + pd.Timedelta(days=1), end_date=day + pd.Timedelta(days=10)).market_open
    return opens.iloc[0]


def _pending(folder):
    """Logged rows still without an outcome."""
    rows = logged(folder)
    if rows.empty:
        return rows
    done = read_csv(Path(folder) / "outcomes.csv")
    have = set() if done.empty else set(zip(done.session.astype(str), done.ticker))
    return rows[[key not in have for key in zip(rows.session.astype(str), rows.ticker)]]


def settle(folder, long):
    """Add outcomes for logged rows whose ten sessions are complete in `long`. Existing outcomes stay."""
    pending = _pending(folder)
    if pending.empty:
        return 0
    bars = long[long.ticker.isin(pending.ticker)]
    if bars.empty:
        return 0
    close = events.matrices(events.repair(bars)[0])["Close"]
    known, sharp, r10 = events.outcomes(close)
    found = []
    for session, rows in pending.groupby("session"):
        day = pd.Timestamp(session)
        if day not in known.index:
            continue
        ready = known.columns[known.loc[day]]
        at = {series.split("~")[0]: series for series in ready}
        found += [{"session": str(day.date()), "ticker": t, "reversal": bool(sharp.at[day, at[t]]), "return_10d": float(r10.at[day, at[t]]),
                   "settled_at": pd.Timestamp.now(tz="UTC").isoformat()} for t in rows.ticker if t in at]
    if found:
        path = Path(folder) / "outcomes.csv"
        save_csv(path, pd.concat([read_csv(path), pd.DataFrame(found)], ignore_index=True))
    return len(found)


def _coverage(long, day, names):
    """Share of the requested stocks with a price on every session the features need.

    Measured against the request, because stocks that never arrive leave no trace in what did.
    """
    if not len(long) or not len(names):
        return 0.0
    recent = sessions_between(day - pd.Timedelta(days=60), day)[-NEEDED:]
    held = long[long.date.isin(recent) & long.ticker.isin(names)].groupby("ticker").date.nunique()
    return float(held.eq(NEEDED).sum() / len(set(names)))


def fetch_session(names, day, opens, clock, fetch, sleep, attempts, wait, new=True, below=None, enough=MIN_COVERAGE):
    """Bars up to `day`, retried while its prices are incomplete and the next session has not opened.

    With `below`, stocks known to cost more are dropped and no longer expected. One that returned
    nothing stays expected, because its price is unknown.
    """
    for attempt in range(attempts):
        long, failed = fetch(names, str((day - HISTORY).date()), str((day + pd.Timedelta(days=1)).date()))
        asked = set(names)
        if below and len(long):
            last = long.sort_values("date").groupby("ticker").Close.last()
            dear = last.index[last > below]
            long, asked = long[~long.ticker.isin(dear)], asked.difference(dear)
        coverage = _coverage(long, day, asked)
        if coverage >= enough or not new or attempt == attempts - 1 or clock() + pd.Timedelta(seconds=wait) >= opens:
            break
        sleep(wait)
    return long, failed, coverage


def _record(folder, artifact, day, long, clock, extra):
    """Rank one session and add it to the end of the sealed log. None if its prices did not arrive in time."""
    rows, _ = events.panel(long)
    rows = _rank_columns(rows[rows.session.eq(day)], artifact)
    for name in model.RANKINGS:
        rows[f"pick_{name}"] = rows.index.isin(model.picks(rows, name).index)
    rows["session"] = str(day.date())
    path = folder / "sessions" / f"{day.date()}.csv"
    previous, opens, stamp = verify(folder), next_open(day), clock()
    if pd.Timestamp(extra.get("received_at", stamp)) >= opens:
        return None
    save_csv(path, rows)
    entry = {"session": str(day.date()), "logged_at": stamp.isoformat(), "next_open": opens.isoformat(), "stocks": len(rows),
             "picks": int(rows.alert.sum()), **extra, "file_sha256": _digest(path.read_bytes()), "previous": previous}
    entry["seal"] = _seal(entry)
    log = folder / "log.jsonl"
    atomic_text(log, (log.read_text(encoding="utf-8") if log.exists() else "") + json.dumps(entry) + "\n")
    return entry


def recover(folder, artifact, day, saved, clock, names):
    """Log earlier sessions this computer missed, oldest first, from copies stored before the next open.

    Only sessions after the last logged one count, so nothing is ever added behind known results.
    """
    log = entries(folder)
    start = pd.Timestamp(log[-1]["session"]) + pd.Timedelta(days=1) if log else pd.Timestamp(registration(folder)["frozen_at"][:10])
    done = []
    for missed in sessions_between(start, day - pd.Timedelta(days=1)) if start < day else []:
        found = saved(str(missed.date()))
        coverage = _coverage(found["bars"], missed, names) if found else 0
        if coverage >= MIN_COVERAGE and _record(folder, artifact, missed, found["bars"], clock, {
                "coverage": round(coverage, 3), "source": "backup", "received_at": found["received_at"].isoformat(),
                "prices_sha256": found["sha256"], "run": found["run"]}):
            done.append(str(missed.date()))
    return done


def log_picks(folder=FORWARD_DIR, workspace=DEFAULT_WORKSPACE, symbols=None, clock=lambda: pd.Timestamp.now(tz="UTC"),
              fetch=market.fetch_bars, sleep=time.sleep, attempts=3, wait=900, saved=None):
    """Score the session that just closed and log every ranking, if the next one has not opened.

    `saved` finds a stored copy of an earlier session; without it, missed sessions stay missed.
    """
    folder = Path(folder)
    artifact = load(folder)
    verify(folder)
    day = completed_session(now=clock())
    opens, status = next_open(day), {"session": str(day.date())}
    listed = set(symbols if symbols is not None else universe(workspace))
    if saved:
        # A backup that cannot be reached must not cost today's session.
        try:
            with writer_lock(folder):
                status["recovered"] = recover(folder, artifact, day, saved, clock, listed)
        except Exception as exc:  # noqa: BLE001 - reported in the status
            status["backup_error"] = f"{type(exc).__name__}: {exc}"
    new = not any(e["session"] == str(day.date()) for e in entries(folder))
    pending = _pending(folder)
    # Once a session is logged, a rerun only needs the stocks still waiting for an outcome.
    names = set(pending.ticker) if len(pending) else set()
    if new:
        names |= listed
    long, failed, coverage = fetch_session(sorted(names), day, opens, clock, fetch, sleep, attempts, wait, new)
    with writer_lock(folder):
        settled = settle(folder, long) if len(long) else 0
        status |= {"settled": settled, "coverage": round(float(coverage), 3), "chunks_failed": len(failed)}
        if not new:
            state = "already_logged"
        elif coverage < MIN_COVERAGE:
            state = "prices_unavailable"
        else:
            entry = _record(folder, artifact, day, long, clock, {"coverage": status["coverage"]})
            state = "logged" if entry else "too_late"
            if entry:
                status |= {"stocks": entry["stocks"], "picks": entry["picks"]}
        status["state"] = state
        path = folder / "status.json"
        before = json.loads(path.read_text(encoding="utf-8")).get("settled_through") if path.exists() else None
        through = str(day.date()) if coverage >= MIN_COVERAGE else before
        save_json(path, status | {"checked_at": clock().isoformat(), "settled_through": through})
        result = report(folder)
        if result["state"] == "final" and not (folder / "verdict.json").exists():
            save_json(folder / "verdict.json", result)
    return status


def paired(table, a, b):
    """Gap between two hit rates with a t interval over blocks of consecutive logged sessions."""
    from scipy.stats import t
    block = np.arange(len(table)) // BLOCK
    count = len(table) // BLOCK
    hits, sizes = ({n: table[f"{kind}_{n}"].to_numpy(float) for n in (a, b)} for kind in ("hits", "known"))
    if not sizes[a].sum() or not sizes[b].sum():
        return None
    rates = {n: hits[n].sum() / sizes[n].sum() for n in (a, b)}
    result = {"gap": float(rates[a] - rates[b]), "ci": None}
    if count >= 2 and len(table) % BLOCK == 0:
        def pull(n):
            return np.bincount(block, hits[n] - rates[n] * sizes[n]) / (sizes[n].sum() / count)
        errors = pull(a) - pull(b)
        half = t.ppf(.975, count - 1) * errors.std(ddof=1) / np.sqrt(count)
        result["ci"] = [float(result["gap"] - half), float(result["gap"] + half)]
    return result


def expected_verdict(log, today):
    """The earliest verdict date, if every session from here on is logged."""
    if len(log) >= TARGET:
        return finished_on(log[TARGET - 1]["session"])
    start = pd.Timestamp(log[-1]["session"]) if log else today
    ahead = sessions_between(start + pd.Timedelta(days=1), start + pd.Timedelta(days=200))
    return str(ahead[TARGET - len(log) - 1 + events.HOLD + GRACE].date())


def report(folder=FORWARD_DIR):
    """Progress so far, and the verdict once the first 60 sessions have finished."""
    verify(folder)
    if (Path(folder) / "verdict.json").exists():
        return json.loads((Path(folder) / "verdict.json").read_text(encoding="utf-8"))
    rules, log = registration(folder), entries(folder)
    result = {"frozen_at": rules["frozen_at"], "trained_days": rules["trained_on"]["ticker_days"], "target": TARGET, "logged": len(log),
              "finished": 0, "state": "collecting", "rankings": {}, "comparisons": {},
              "expected": expected_verdict(log, completed_session())}
    if not log:
        return result
    first = pd.Timestamp(log[0]["session"])
    result |= {"first": log[0]["session"], "last": log[-1]["session"], "missed": len(sessions_between(first, log[-1]["session"])) - len(log),
               "recovered": sum(e.get("source") == "backup" for e in log)}
    status = Path(folder) / "status.json"
    through = json.loads(status.read_text(encoding="utf-8"))["settled_through"] if status.exists() else None
    due = [e["session"] for e in log if through and finished_on(e["session"]) <= through][:TARGET]
    outcomes = read_csv(Path(folder) / "outcomes.csv")
    if not due or outcomes.empty:
        return result
    rows = logged(folder)
    rows = rows[rows.session.astype(str).isin(due)].merge(outcomes[["session", "ticker", "reversal", "return_10d"]], on=["session", "ticker"], how="left")
    table = pd.DataFrame(index=due)
    for name in model.RANKINGS:
        picked = rows[rows[f"pick_{name}"].astype(bool)]
        known = picked[picked.reversal.notna()].assign(reversal=lambda d: d.reversal.astype(float))
        by = known.groupby("session").reversal.agg(["sum", "size"]).reindex(due, fill_value=0)
        table[f"hits_{name}"], table[f"known_{name}"] = by["sum"], by["size"]
        result["rankings"][name] = {"picks": len(picked), "unknown": len(picked) - len(known),
                                    "reversal": float(known.reversal.mean()) if len(known) else None,
                                    "median_return": float(known.return_10d.median()) if len(known) else None}
    # Intervals need whole blocks; the shares above use every finished session.
    whole = table.iloc[:len(table) // BLOCK * BLOCK] if len(table) >= 2 * BLOCK else table
    result["finished"], result["state"] = len(due), "final" if len(due) == TARGET else "provisional"
    for label, (a, b) in COMPARISONS.items():
        found = paired(whole, a, b)
        if found and result["state"] == "final":
            found["confirmed"] = found["ci"][0] > 0
        result["comparisons"][label] = found
    return result
