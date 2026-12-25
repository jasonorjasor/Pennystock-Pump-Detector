"""`observatory.py social ...` commands."""
from datetime import datetime, timezone
from pathlib import Path

from ..calendar import completed_session, sessions_between
from ..lab import MARKET_DIR
from ..storage import DEFAULT_WORKSPACE, read_csv
from . import DB_PATH, SITE_PATH
from .collect import collect_bluesky, collect_reddit
from .halts import collect_halts
from .store import open_store

# Thirty sessions of history before the study's first alert, plus the scoring baseline.
DEFAULT_SINCE = "2026-07-01"
HALTS_SINCE = "2026-09-11"


def tracked_tickers(workspace=DEFAULT_WORKSPACE):
    observations = read_csv(Path(workspace) / "observations.csv")
    if observations.empty:
        raise ValueError("No scanned tickers yet; run: python observatory.py daily")
    return sorted(observations.ticker.astype(str).unique())


def collect(tickers=None, since=DEFAULT_SINCE, workspace=DEFAULT_WORKSPACE, db=DB_PATH):
    start = datetime.fromisoformat(since).replace(tzinfo=timezone.utc)
    names = [t.upper() for t in tickers] if tickers else tracked_tickers(workspace)
    with open_store(db) as store:
        reddit = collect_reddit(store)
        bluesky = collect_bluesky(store, names, start)
    return {"state": "partial" if bluesky["failed"] or reddit["error"] else "complete",
            "tickers": len(names), "bluesky": bluesky, "reddit": reddit}


def halts(since=HALTS_SINCE, limit=5, db=DB_PATH, workspace=None):
    with open_store(db) as store:
        result = collect_halts(store, sessions_between(since, completed_session()), limit)
    return {"state": "partial" if result["failed"] else "complete"} | result


def build(workspace=DEFAULT_WORKSPACE, db=DB_PATH, out=SITE_PATH, market=MARKET_DIR):
    from ..lab.forward import FORWARD_DIR
    from .site import build_site
    return build_site(workspace, db, out, market, FORWARD_DIR if Path(workspace) == DEFAULT_WORKSPACE else None)


def add_parser(sub):
    parser = sub.add_parser("social", help="Collect and score social attention")
    commands = parser.add_subparsers(dest="social_command", required=True)
    commands.add_parser("reddit", help="Save daily ApeWisdom feeds and export them for Claude")
    c = commands.add_parser("collect", help="Fetch new posts and fill any gaps in history")
    c.add_argument("--tickers", nargs="+", help="Defaults to every ticker the study has scanned")
    c.add_argument("--since", default=DEFAULT_SINCE, help="YYYY-MM-DD; history already collected is not fetched again")
    h = commands.add_parser("halts", help="Fetch Nasdaq trading halts, one session a minute")
    h.add_argument("--since", default=HALTS_SINCE)
    h.add_argument("--limit", type=int, default=5, help="Most sessions to fetch in one run")
    b = commands.add_parser("build", help="Rebuild the results page")
    b.add_argument("--out", type=Path, default=SITE_PATH)
    b.add_argument("--market", type=Path, default=MARKET_DIR, help="Folder with the `lab build` results")
    for item in (c, h, b):
        item.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
        item.add_argument("--db", type=Path, default=DB_PATH)


def run(social_command, **args):
    if social_command == "reddit":
        from .ape import run_daily
        return run_daily()
    return {"collect": collect, "halts": halts, "build": build}[social_command](**args)
