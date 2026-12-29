"""`observatory.py lab ...`: market history, the results built from it, and the forward test."""
import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import pandas as pd

from ..calendar import completed_session
from ..storage import DEFAULT_WORKSPACE, save_json
from . import MARKET_DIR, backtest, backup, events, forward, market, model, replicate


def add_parser(sub):
    lab = sub.add_parser("lab", help="Test the alert rule and a model on the whole market")
    actions = lab.add_subparsers(dest="lab_action", required=True)
    get = actions.add_parser("download", help="Daily prices for every listed common stock (about ten minutes)")
    get.add_argument("--through", help="Latest session to include")
    build = actions.add_parser("build", help="Replication, backtest and model results (about two minutes)")
    freeze = actions.add_parser("freeze", help="Train once and register the forward test; cannot be repeated")
    log = actions.add_parser("log", help="Log the frozen model's picks for the session that just closed")
    report = actions.add_parser("forward", help="Check the forward log and show its progress")
    save = actions.add_parser("capture", help="Save the latest session's prices, sealed; run by the backup")
    save.add_argument("--folder", type=Path, default=backup.FOLDER)
    count = actions.add_parser("reference", help="Recount the past rates shown by the stock check, after `lab build`")
    sec = actions.add_parser("filings", help="Test whether SEC filings warn early, after `lab build`; needs SEC_CONTACT set to download")
    before = actions.add_parser("past", help="Test whether a stock's age, splits or insiders warn early, after `lab filings`")
    actions.add_parser("talk", help="Compare when people posted with when the price jumped, after `lab build` and `social collect`")
    actions.add_parser("gone", help="Add delisted companies in a second folder, after scripts/get_removed_prices.py")
    actions.add_parser("stamp", help="Prove when each live test entry existed; the daily run does this too")
    actions.add_parser("higher", help="Test the warnings on stocks from $5 to $20, after `lab gone`")
    actions.add_parser("sudden", help="Test the warnings on normally quiet stocks that suddenly trade heavily, after `lab gone`")
    own = actions.add_parser("statements", help="Test whether cash, share counts, debts or sales warn early, after `lab past`; needs SEC_CONTACT set to download")
    for parser in (get, build, count, sec, before, own):
        parser.add_argument("--folder", type=Path, default=MARKET_DIR)
    for parser in (freeze, log, report):
        parser.add_argument("--folder", type=Path, default=forward.FORWARD_DIR)
    for parser in (get, build, count, sec, before, own, freeze, log, report, save):
        parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)


def _model(folder):
    predictions = model.walk_forward(pd.read_parquet(Path(folder) / "panel.parquet"))
    predictions.to_parquet(Path(folder) / "predictions.parquet", index=False)
    return model.evaluate(predictions)


def build(folder=MARKET_DIR):
    folder = Path(folder)
    panel, matrices = events.panel(market.load(folder))
    repairs = panel.attrs.pop("repairs")
    panel.to_parquet(folder / "panel.parquet", index=False)
    # The model runs beside the backtest; neither needs the other's result.
    # A fresh process: a copied one (Linux before Python 3.14) can freeze once model threads have run.
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as pool:
        fitted = pool.submit(_model, folder)
        results = {"repairs": repairs, "replication": replicate.replicate(panel), "backtest": backtest.backtest(panel, matrices)}
        results["model"] = fitted.result()
    predictions = pd.read_parquet(folder / "predictions.parquet")
    chosen = model.picks(predictions, "boosted")[["session", "ticker"]].assign(alert=True)
    flagged = panel.drop(columns="alert").merge(chosen, on=["session", "ticker"], how="inner")
    results["model_backtest"] = backtest.backtest(flagged, matrices)
    save_json(folder / "results.json", results)
    return results


def run(lab_action, workspace=DEFAULT_WORKSPACE, folder=MARKET_DIR, through=None):
    if lab_action == "download":
        day = completed_session(through)
        return market.download(day + pd.Timedelta(days=1), symbols=market.listed_symbols(workspace), folder=folder)
    if lab_action == "freeze":
        return {"state": "complete"} | forward.freeze(folder)
    if lab_action == "log":
        return forward.log_picks(folder, workspace, saved=backup.saved_session)
    if lab_action == "capture":
        return backup.capture(folder)
    if lab_action == "reference":
        from ..check import build_reference
        return build_reference(folder, workspace)
    if lab_action == "filings":
        from . import filings
        panel = pd.read_parquet(Path(folder) / "panel.parquet", columns=["session", "ticker"])
        filings.download(os.environ.get("SEC_CONTACT"), panel.ticker.unique(), panel.session.max(), folder)
        found = filings.evaluate(folder)
        return {"state": "complete", "results": str(Path(folder) / "filings.json"), "useful": [n for n, r in found["signs"].items() if r["useful"]],
                "model_improved": found["model"]["useful"]}
    if lab_action == "past":
        from . import past
        got = past.download(folder)
        if got["failed"]:
            return got
        found = past.evaluate(folder)
        return {"state": "complete", "results": str(Path(folder) / "past.json"), "useful": [n for n, r in found["signs"].items() if r["useful"]]}
    if lab_action == "stamp":
        from . import stamp
        return {"timestamps": stamp.stamp()}
    if lab_action == "higher":
        from . import higher
        result = higher.evaluate() | {"named_stocks": higher.before()}
        higher.count()
        return result
    if lab_action == "sudden":
        from . import sudden
        result = sudden.evaluate()
        sudden.count()
        return {kind: {k: part[k] for k in ("days", "stocks", "fell", "fell_on_rated_days", "lead", "levels", "model_passed")} for kind, part in result.items()}
    if lab_action == "gone":
        from . import gone
        return gone.build()
    if lab_action == "talk":
        from . import talk
        return {"state": "complete"} | talk.evaluate(folder)
    if lab_action == "statements":
        from . import statements
        statements.download(os.environ.get("SEC_CONTACT"), folder)
        found = statements.evaluate(folder)
        return {"state": "complete", "results": str(Path(folder) / "statements.json"), "useful": [n for n, r in found["signs"].items() if r["useful"]],
                "also_when_late": [n for n, r in found["signs"].items() if r["shown"]]}
    if lab_action == "forward":
        return forward.report(folder)
    results = build(folder)
    rankings = {r["ranking"]: round(r["reversal"], 3) for r in results["model"]["rankings"]}
    return {"state": "complete", "results": str(Path(folder) / "results.json"), "alerts": results["replication"]["alerts"],
            "matched_excess": round(results["replication"]["matched_excess"], 3), "reversal_by_ranking": rankings}
