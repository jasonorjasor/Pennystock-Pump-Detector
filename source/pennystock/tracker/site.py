"""Build the self-contained results page. Publishes aggregates only: no post text, links or authors."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..core import metrics
from ..storage import atomic_text, read_csv
from . import evaluate, halts, signals
from .store import open_store

TEMPLATE = Path(__file__).with_name("page.html")
RECENT = 5
BASELINES = {"volume_only_v1": "Day's highest relative volume", "largest_gainer_v1": "Day's biggest gainer"}


def attention_headline(study):
    """The heading follows the intervals, so new data cannot leave a stale claim on the page."""
    if study is None:
        return "Not enough collected posts to compare yet"
    before, day = study["phases"]["before"]["ci"], study["phases"]["alert_day"]["ci"]
    if before[0] > 0:
        return "People start talking before the alert"
    if day[0] > 0:
        return "The talk starts when the price moves, not before"
    return "No clear change in talk around alerts"


def comparison(workspace, rates):
    rows = [{"label": "Any ordinary day, same tickers", "rate": rates["ordinary_rate"], "n": rates["ordinary_n"]}]
    picks = read_csv(Path(workspace) / "baseline_outcomes.csv")
    for key, label in BASELINES.items():
        if not picks.empty:
            m = metrics(picks[picks.baseline.eq(key)])
            if m["final"]:
                rows.append({"label": label, "rate": m["rate"] / 100, "n": m["final"]})
    return rows + [{"label": "An alert fired", "rate": rates["alert_rate"], "n": rates["alert_n"], "focus": True}]


def board(attention, days, reddit):
    """Latest activity per ticker, most unusual first."""
    rows = []
    alerts = days[days.alert].groupby("ticker").session.max()
    for ticker, frame in attention.groupby("ticker"):
        recent = frame.sort_values("session").tail(RECENT)
        known = recent.surprise.dropna()
        rows.append({"ticker": ticker, "authors": [None if np.isnan(v) else int(v) for v in recent.authors],
                     "surprise": float(known.max()) if len(known) else None,
                     "reddit": reddit.get(ticker, 0) if reddit else None, "last_alert": alerts.get(ticker)})
    return sorted(rows, key=lambda r: (r["surprise"] is None, -(r["surprise"] or 0), r["ticker"]))


def market_results(folder, store):
    """What `lab build` found, trimmed to what the page shows. None until it has been run."""
    path = Path(folder) / "results.json" if folder else None
    if path is None or not path.exists():
        return None
    r = json.loads(path.read_text(encoding="utf-8"))
    panel = pd.read_parquet(path.with_name("panel.parquet"), columns=["session", "ticker", "alert", "known", "reversal"])
    def trades(name, wanted):
        runs = {(x["side"], x["cost"], x["borrow"]): x for x in r[name]["runs"]}
        return [runs[key] for key in wanted]
    return {"repairs": r["repairs"], "replication": r["replication"],
            "model": {k: r["model"][k] for k in ("first", "last", "days", "rankings", "versus", "by_quarter")},
            "alert_trades": trades("backtest", [("buy", .01, 0), ("short", 0, 0), ("short", .01, 0), ("short", .01, 1)]),
            "model_trades": trades("model_backtest", [("short", .01, 0), ("short", .01, 1), ("short", .01, 3)]),
            "positions": [r["backtest"]["positions"], r["model_backtest"]["positions"]],
            "tail": r["backtest"]["largest_one_percent"], "halts": halts.evidence(store, panel)}


def live_test(folder):
    """Progress of the frozen model's forward test. A record that fails its own check stops the build."""
    if folder is None or not (Path(folder) / "registration.json").exists():
        return None
    from ..lab import forward
    return forward.report(folder)


def payload(workspace, db, market=None, live=None):
    study = json.loads((Path(workspace) / "study.json").read_text(encoding="utf-8"))
    days = evaluate.study_days(workspace, study["started_session"])
    bars = evaluate.archived_bars(workspace)
    # Sessions recovered later never count toward the prospective result.
    rates = evaluate.base_rate(evaluate.day_outcomes(days[~days.late], bars))
    if rates is None:
        raise ValueError("The study has no finished alerts to report yet")
    latest = str(days.session.max())
    events = evaluate.first_alerts(days, bars)
    with open_store(db) as store:
        posts = signals.load_posts(store)
        automated = signals.automated_authors(posts)
        first = store.db.execute("SELECT MIN(start) FROM coverage WHERE status='complete'").fetchone()[0]
        if first is None:
            raise ValueError("No social data yet; run: python observatory.py social collect")
        span = (pd.Timestamp(first).tz_localize(None).normalize(), latest)
        attention = signals.daily_attention(store, *span)
        people = signals.daily_attention(store, *span, exclude=automated)
        copies = signals.copy_paste_groups(posts)
        newest = store.db.execute("SELECT MAX(observed_at) FROM reddit").fetchone()[0]
        reddit = {r["ticker"]: r["mentions"] for r in store.rows("SELECT * FROM reddit WHERE observed_at=?", (newest,))}
        lab = market_results(market, store)
    unique = posts.drop_duplicates("id")
    result = evaluate.event_study(attention, events)
    return {
        "through": latest, "started": study["started_session"], "record": evaluate.record_quality(days, study["started_session"], latest),
        "market": lab, "live": live_test(live), "rates": rates, "comparison": comparison(workspace, rates),
        "headline": attention_headline(result), "events": result,
        "events_without_automated": evaluate.event_study(people, events),
        "posts": len(unique), "accounts": int(unique.author.nunique()), "automated_accounts": len(automated),
        "automated_share": float(unique.author.isin(automated).mean()) if len(unique) else 0.0,
        "copy_groups": len(copies), "since": str(span[0].date()),
        "unsearchable": sorted(t for t, f in attention.groupby("ticker") if f.authors.isna().all()),
        "board": board(attention, days, reddit),
    }


def build_site(workspace, db, out, market=None, live=None):
    data = payload(workspace, db, market, live)
    # "<" is escaped so no value can close the script element.
    text = json.dumps(data, allow_nan=False, default=str).replace("<", "\\u003c")
    atomic_text(out, TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", text))
    return {"state": "complete", "page": str(out), "through": data["through"], "headline": data["headline"]}
