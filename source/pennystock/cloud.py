"""The day's work on a hosted computer, which may start late, twice or not at all.

Every run looks at what the last finished session still needs and does only that, so any later run
can pick up where an earlier one stopped. `compare` checks two computers' records against each other.
"""
from pathlib import Path

from .calendar import completed_session
from .pipeline import HEALTHY, utcnow
from .storage import DEFAULT_WORKSPACE, ROOT, read_csv, save_json

RUNS = ROOT / "runs"
DISCOVERY_DAYS, REVALIDATION_DAY = (1, 4), 4  # Tuesday and Friday; Friday.


def _scanned(workspace, session):
    """Whether most of the watchlist has a usable row. A few tickers are always delisted or halted."""
    rows = read_csv(Path(workspace) / "observations.csv")
    rows = rows[rows.session.eq(session)] if len(rows) else rows
    return bool(len(rows)) and bool(rows.scan_status.isin(HEALTHY).mean() >= .5)


def _picked(session):
    from .lab import forward
    return any(e["session"] == session for e in forward.entries(forward.FORWARD_DIR))


def run(workspace=DEFAULT_WORKSPACE, last_try=False):
    """Finish the last completed session. `partial` means the final try ended without it."""
    from .cli import _log_model_picks, daily
    from .discovery import discover, read_registry, revalidate
    day = completed_session()
    session, watchlist = str(day.date()), RUNS / "watchlist.txt"
    did = []
    if not _scanned(workspace, session):
        daily(workspace, watchlist=watchlist, attempts=1)
        did.append("daily")
    elif not _picked(session):
        _log_model_picks(workspace, attempts=1)
        did.append("picks")
    status = {"session": session, "scanned": _scanned(workspace, session), "picked": _picked(session)}
    status["done"] = status["scanned"] and status["picked"]
    if status["done"] and day.weekday() in DISCOVERY_DAYS and not discover(workspace)["cached"]:
        did.append("discovery")
    if status["done"] and day.weekday() == REVALIDATION_DAY and not any(
            r["as_of"] == session for r in read_registry(workspace)["revalidation_runs"]):
        revalidate(workspace)
        did.append("revalidation")
    save_json(RUNS / "cloud.json", status | {"did": did, "checked_at": utcnow()})
    return {"state": "complete" if status["done"] else "partial" if last_try else "waiting"} | status | {"did": did}


def compare(other, runs=RUNS):
    """Sessions both computers recorded on their own, and whether they agree."""
    from .lab import forward
    keys = ["session", "ticker"]
    ours, theirs = (read_csv(Path(r) / "observatory_v2" / "observations.csv") for r in (runs, other))
    both = ours.merge(theirs, on=keys, suffixes=("", "_other"))
    both = both[both.attempt_id.ne(both.attempt_id_other)]
    both["same"] = both.scan_status.eq(both.scan_status_other) & both.pump_score.fillna(-1).eq(both.pump_score_other.fillna(-1))
    scans = [{"session": s, "tickers": len(g), "same": int(g.same.sum()), "different": g.ticker[~g.same].tolist()}
             for s, g in both.groupby("session")]
    ours, theirs = (forward.logged(Path(r) / "forward_v1") for r in (runs, other))
    picks = []
    if len(ours) and len(theirs):
        for session in sorted(set(ours.session) & set(theirs.session)):
            a, b = (x[x.session.eq(session)] for x in (ours, theirs))
            a, b = (set(x.ticker[x.pick_boosted.astype(bool)]) for x in (a, b))
            picks.append({"session": session, "ours": len(a), "theirs": len(b), "in_both": len(a & b)})
    return {"state": "complete", "scans": scans, "picks": picks}


def add_parser(sub):
    cloud = sub.add_parser("cloud", help="Run the day's work on a hosted computer, or compare two computers")
    actions = cloud.add_subparsers(dest="cloud_action", required=True)
    work = actions.add_parser("run", help="Do whatever the last session still needs")
    work.add_argument("--last-try", action="store_true", help="Fail if the session is still unfinished afterwards")
    check = actions.add_parser("compare", help="Compare this record with another copy of runs/")
    check.add_argument("folder", type=Path)


def command(cloud_action, last_try=False, folder=None):
    return run(last_try=last_try) if cloud_action == "run" else compare(folder)
