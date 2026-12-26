import argparse
from pathlib import Path
from .storage import DEFAULT_WORKSPACE, ROOT
from .pipeline import scan, track, import_legacy, demo, report


def daily(workspace=DEFAULT_WORKSPACE, session=None, prices_dir=None, watchlist=None, attempts=3):
    """Run the routine workflow and report partial coverage as one result."""
    import json
    from .discovery import initialize_registry, list_candidates
    from .research import research_readiness
    from .pipeline import utcnow
    from .storage import atomic_text, save_json, writer_lock
    started = utcnow()
    initialize_registry(workspace, watchlist or ROOT / "source/MAIN/watchlist.txt")
    from .study import ensure_study, record_baselines, track_baselines, study_report
    ensure_study(workspace, session)
    scan_result = scan(workspace, session=session, watchlist=watchlist, mode="approved", prices_dir=prices_dir)
    record_baselines(workspace, scan_result["session"])
    # Today's scan is already saved, so a problem with old sessions cannot cost a new one.
    from .catchup import catch_up
    try:
        caught_up = catch_up(workspace, through=scan_result["session"], prices_dir=prices_dir)
    except Exception as exc:
        caught_up = {"state": "failed", "recovered": 0, "error": f"{type(exc).__name__}: {exc}"}
    track_result = track(workspace, as_of=session, prices_dir=prices_dir)
    baseline_result = track_baselines(workspace, as_of=session, prices_dir=prices_dir)
    readiness = research_readiness(workspace)
    partial = scan_result["state"] == "partial" or track_result["state"] == "partial" or baseline_result["state"] == "partial"
    candidates = list_candidates(workspace, "needs_review")
    social_failures = sum(r["coverage_status"] not in {"complete", "not_collected"} for r in readiness["rows"])
    result = {"state": "partial" if partial else "complete", "scan": scan_result,
            "tracking": track_result, "baseline_tracking": baseline_result, "catch_up": caught_up, "readiness": readiness,
            "briefing": str(Path(workspace) / "briefing.md")}
    job = {"kind": "daily", "started_at": started, "finished_at": utcnow(), "state": result["state"],
           "session": scan_result["session"], "score_version": scan_result["score_version"],
           "attempt_id": scan_result["attempt_id"], "errors": scan_result.get("counts", {}).get("fetch_failed", 0),
           "catch_up": caught_up}
    with writer_lock(workspace):
        path = Path(workspace) / "daily_jobs.json"
        jobs = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        if not any(r["attempt_id"] == job["attempt_id"] for r in jobs):
            jobs.append(job)
            save_json(path, jobs)
        summary = json.loads((Path(workspace) / "summary.json").read_text(encoding="utf-8"))
        study = study_report(workspace, scan_result["session"])
        atomic_text(Path(workspace) / "briefing.md", "# Microcap Observatory daily briefing\n\n"
            f"Session: {scan_result['session']}\n\nScan coverage: {scan_result['state']} {scan_result.get('counts', {})}\n\n"
            f"Recorded alerts: {summary['total']}\n\nPending outcomes: {summary['pending']}\n\n"
            f"Candidates awaiting review: {len(candidates)}\n\nSocial coverage failures: {social_failures}\n\n"
            f"Study progress: {study['completed_sessions']}/{study['target_sessions']} sessions scanned on time\n\n"
            f"Recovered late today: {caught_up['recovered']}\n\n"
            f"Next evaluation gate: {study['next_gate']}\n\n"
            "Scores describe unusual evidence; they are not fraud probabilities or investment advice.\n")
    # Last, because it downloads thousands of stocks. Everything above is already saved.
    if session is None and prices_dir is None and Path(workspace) == DEFAULT_WORKSPACE:
        result["forward"] = _log_model_picks(workspace, attempts)
    return result


def _count_reddit():
    """Save today's Reddit mention counts. They cannot be fetched later, and a social sign needs months of them to be tested."""
    from . import tracker
    from .tracker.collect import collect_reddit
    from .tracker.store import open_store
    if not tracker.DB_PATH.exists():
        return "off"
    try:
        with open_store(tracker.DB_PATH) as store:
            found = collect_reddit(store)
        return f"failed ({found['error']})" if found["error"] else found["tickers"]
    except Exception as exc:
        return f"failed ({type(exc).__name__}: {exc})"


def _log_model_picks(workspace, attempts=3):
    """Run the forward test if one is registered. A failure here never fails the daily job."""
    from .lab import backup, forward, market
    if not (forward.FORWARD_DIR / "registration.json").exists():
        return None
    # Only the main computer holds the key that opens the backup.
    backed_up, kept = backup.KEY_FILE.exists(), {}

    def fetch(names, start, end):
        bars, failed = market.fetch_bars(names, start, end)
        kept.update(names=names, bars=bars)
        return bars, failed
    try:
        status = forward.log_picks(workspace=workspace, attempts=attempts, saved=backup.saved_session if backed_up else None, fetch=fetch)
    except Exception as exc:
        status = {"state": "failed", "error": f"{type(exc).__name__}: {exc}"}
    # After the picks are saved, and before the slower page. It must reach the calendars before the next open.
    if backed_up:
        try:
            from .lab import stamp
            status["timestamps"] = stamp.stamp(forward.FORWARD_DIR)
        except Exception as exc:
            status["timestamps"] = f"failed ({type(exc).__name__}: {exc})"
    # The page rates every stock from the prices just downloaded. A rerun of a logged session has only a few of them.
    if backed_up and "bars" in kept and status["state"] != "already_logged":
        try:
            from . import page
            from .calendar import completed_session
            from .discovery import read_registry
            from .lab import higher
            bars, names, wider = page.widen(kept["bars"], kept["names"], completed_session(), workspace, market.fetch_bars)
            added, told = page.extras(bars, completed_session(), workspace)
            status |= wider | told
            status["page"] = page.save(bars, names, forward.load(), read_registry(workspace), second=higher.load(), **added)
            from . import online
            status["online"] = online.daily()
        except Exception as exc:
            status["page"] = f"failed ({type(exc).__name__}: {exc})"
        status["reddit"] = _count_reddit()
    if backed_up:
        try:
            status["backup_through"] = backup.last_saved()
        except Exception as exc:
            status["backup_through"] = f"unknown ({type(exc).__name__})"
    path = Path(workspace) / "briefing.md"
    from .storage import atomic_text
    atomic_text(path, path.read_text(encoding="utf-8") + f"\nModel picks: {status['state']} {status.get('picks', '')}\n"
                f"\nRecovered from the backup: {', '.join(status.get('recovered', [])) or 'none'}. Backup holds prices through: {status.get('backup_through', 'not used here')}\n"
                + (f"\nTimestamps: {status['timestamps']}\n" if "timestamps" in status else "")
                + (f"\nPublic page: {status['online']}\n" if "online" in status else ""))
    return status


def main(argv=None):
    parser = argparse.ArgumentParser(description="Microcap Observatory: completed-session research")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scan", help="Scan once and record all ticker statuses")
    s.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    s.add_argument("--session", help="YYYY-MM-DD; defaults to latest completed NYSE session")
    s.add_argument("--historical-run", type=Path)
    s.add_argument("--watchlist", type=Path, default=ROOT / "source/MAIN/watchlist.txt")
    s.add_argument("--watchlist-mode", dest="mode", choices=["approved", "union_selected", "union_tier1", "override"], default="approved")
    s.add_argument("--prices-dir", type=Path, help="Offline OHLCV: TICKER.csv or TICKER/signals.csv")
    t = sub.add_parser("track", help="Update provisional outcomes; finalized outcomes stay frozen")
    t.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    t.add_argument("--as-of", help="Completed session cutoff")
    t.add_argument("--prices-dir", type=Path)
    i = sub.add_parser("import-legacy", help="Import alerts into a separate reconstruction workspace")
    i.add_argument("source", type=Path)
    i.add_argument("--workspace", type=Path, required=True)
    b = sub.add_parser("backtest", help="Create a new historical run with shared v2 rules")
    b.add_argument("--start")
    b.add_argument("--end")
    b.add_argument("--tickers", nargs="+")
    b.add_argument("--prices-dir", type=Path)
    b.add_argument("--run-name")
    a = sub.add_parser("analyze", help="Refresh descriptive episodes in a v2 historical run")
    a.add_argument("--run", type=Path)
    d = sub.add_parser("demo", help="Offline demo: local archived bars or fictional data on a fresh clone")
    d.add_argument("--workspace", type=Path)
    r = sub.add_parser("report", help="Read the current cohort metrics without downloads")
    r.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    u = sub.add_parser("universe-init", help="Preserve watchlist candidates as unverified research records")
    u.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    u.add_argument("--watchlist", type=Path, default=ROOT / "source/MAIN/watchlist.txt")
    us = sub.add_parser("universe-update", help="Record a candidate revision with its reason and evidence")
    us.add_argument("ticker")
    us.add_argument("--reason", required=True)
    us.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    us.add_argument("--membership", choices=["research", "archived"], default="research")
    us.add_argument("--issuer")
    us.add_argument("--venue")
    us.add_argument("--security-status", choices=["unverified", "active", "inactive"], default="unverified")
    us.add_argument("--validation-source")
    us.add_argument("--data-availability", default="unknown")
    us.add_argument("--notes")
    si = sub.add_parser("social-import", help="Import a permitted JSON evidence export")
    si.add_argument("source", type=Path)
    si.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    si.add_argument("--profile", choices=["subreddit-export"])
    sf = sub.add_parser("social-features", help="Record a retrospective attention evaluation")
    sf.add_argument("ticker")
    sf.add_argument("source")
    sf.add_argument("--end", required=True, help="Timezone-aware ISO window end")
    sf.add_argument("--window", choices=["1h", "6h", "24h", "7d"], default="24h")
    sf.add_argument("--query-scope")
    sf.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    sd = sub.add_parser("social-demo", help="Create a separate fictional social evidence demo")
    sd.add_argument("--workspace", type=Path)
    rr = sub.add_parser("research-readiness", help="Read-only listing and social evidence readiness report")
    rr.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    rr.add_argument("--as-of", help="Timezone-aware report cutoff; defaults to now")
    rr.add_argument("--window", choices=["1h", "6h", "24h", "7d"], default="24h")
    dy = sub.add_parser("daily", help="Run approved-universe scan, tracking, readiness, and briefing")
    dy.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    dy.add_argument("--session")
    dy.add_argument("--prices-dir", type=Path)
    dy.add_argument("--watchlist", type=Path, default=ROOT / "source/MAIN/watchlist.txt")
    di = sub.add_parser("discover", help="Rank low-priced listed securities for human review")
    di.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    di.add_argument("--session")
    di.add_argument("--max-price", type=float, default=5.0)
    di.add_argument("--symbols-dir", type=Path, help="Offline nasdaq.txt and other.txt directory")
    di.add_argument("--prices-dir", type=Path)
    di.add_argument("--max-new", type=int, default=10)
    di.add_argument("--force", action="store_true", help="Repeat discovery for an already recorded session")
    c = sub.add_parser("candidates", help="List or change candidate review state")
    cs = c.add_subparsers(dest="candidate_command", required=True)
    cl = cs.add_parser("list")
    cl.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    cl.add_argument("--state", dest="state_filter", choices=["discovered", "needs_review", "approved", "rejected", "expired", "held", "archived"])
    for action in ("approve", "reject", "hold", "archive"):
        cp = cs.add_parser(action)
        cp.add_argument("ticker")
        cp.add_argument("--reason", required=True)
        cp.add_argument("--reviewer", default="project-owner")
        cp.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
        if action in {"approve", "reject"}:
            cp.add_argument("--identity-checked", action="store_true")
            cp.add_argument("--liquidity-checked", action="store_true")
            cp.add_argument("--catalyst-category", choices=["none_found", "company_news", "sec_filing", "analyst_or_media", "unknown"], required=True)
            cp.add_argument("--corporate-action", choices=["none_found", "split", "offering", "symbol_change", "other", "unknown"], required=True)
            cp.add_argument("--data-quality", choices=["complete", "partial", "failed", "unknown"], required=True)
            cp.add_argument("--evidence-url")
    cr = cs.add_parser("revalidate")
    cr.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    cr.add_argument("--as-of")
    cu = sub.add_parser("catch-up", help="Recover missed sessions and retry failed prices")
    cu.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    cu.add_argument("--through", help="Latest session; earlier ones are checked")
    study = sub.add_parser("study", help="Read the registered prospective-study status and baseline comparison")
    study.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    study.add_argument("--as-of")
    sn = sub.add_parser("social-nominate", help="Nominate one eligible elevated social evaluation for review")
    sn.add_argument("evaluation_id")
    sn.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    from .tracker.commands import add_parser, run as social
    from .lab.commands import add_parser as add_lab, run as lab
    from .cloud import add_parser as add_cloud, command as cloud
    add_parser(sub)
    add_lab(sub)
    add_cloud(sub)
    look = sub.add_parser("check", help="Look one stock up before buying it")
    look.add_argument("ticker")
    page = sub.add_parser("page", help="Open the stock check page, on this computer only")
    page.add_argument("--port", type=int, default=8600)
    page.add_argument("--update", action="store_true", help="Download prices and rate every stock first; the daily run also does this")
    page.add_argument("--demo", action="store_true", help="Show made-up companies; needs no downloads")
    page.add_argument("--export", metavar="FOLDER", help="Save the version that may be shared, without prices, and stop")
    page.add_argument("--no-open", action="store_true", help="Do not open a browser")
    args = vars(parser.parse_args(argv))
    command = args.pop("command")
    try:
        from .history import backtest, analyze_existing
        from .social import universe_init, universe_update, social_import, social_features, social_demo
        from .research import research_readiness
        if command == "check":
            from .check import look_up, text
            result = text(look_up(**args))
        elif command == "page":
            from .page import command as open_page
            result = open_page(**args)
        elif command == "candidates":
            from .discovery import change_candidate, list_candidates, revalidate
            action = args.pop("candidate_command")
            if action == "list":
                result = list_candidates(**args)
            elif action == "revalidate":
                result = revalidate(**args)
            else:
                state = {"approve": "approved", "reject": "rejected", "hold": "held", "archive": "archived"}[action]
                review_keys = ["identity_checked", "liquidity_checked", "catalyst_category",
                               "corporate_action", "data_quality", "evidence_url"]
                review = {key: args.pop(key) for key in review_keys if key in args}
                if review:
                    args["review"] = review
                result = change_candidate(new_state=state, **args)
        else:
            from .discovery import discover, nominate_from_social
            from .study import study_report
            from .catchup import catch_up
            result = {"catch-up": catch_up, "scan": scan, "track": track, "import-legacy": import_legacy,
                  "backtest": backtest, "analyze": analyze_existing, "demo": demo, "report": report,
                  "universe-init": universe_init, "social-import": social_import,
                  "universe-update": universe_update,
                  "social-features": social_features, "social-demo": social_demo,
                  "research-readiness": research_readiness, "daily": daily,
                  "social-nominate": nominate_from_social,
                  "discover": discover, "study": study_report, "social": social, "lab": lab, "cloud": cloud}[command](**args)
    except ModuleNotFoundError as exc:
        parser.exit(2, "Error: Missing project dependency " + str(exc) +
                    ". Run .\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt -c requirements-tested.txt, then use .\\.venv\\Scripts\\python.exe.\n")
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    print(result)
    return 1 if isinstance(result, dict) and result.get("state") == "partial" else 0
