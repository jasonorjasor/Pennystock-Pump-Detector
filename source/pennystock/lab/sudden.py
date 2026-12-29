"""Do the warnings work on a normally quiet stock on the day it takes off?

The stock check gives no rating when a stock trades under $250,000 on a typical day. On 2026-12-29 a look at 59
stocks that had just lost half their value in a day found that 33 had no rating the evening before, 28 of them for
this reason (first written as 30, a miscount corrected after the test). One had risen 492% that day. This tests whether such days can be rated. Written and committed on
2026-12-29, before any outcome on these days was counted. Known by then: those 59 crashes, and how many such days,
stocks and alerts there are.

Days: up to $20 as traded, under $250,000 on a typical day, and at least $250,000 that day. The usual ten-session
rule for a sharp fall, delisted companies included. Days after 2026-10-30 are left out, because their outcomes
overlap the crashes that led to this test. As before, stocks above $5 need normal swings of at least 1% a day, and
the ten stocks in the SEC complaint are left out. Stocks at $5 or less and above $5 are judged apart.

1. The model, unchanged: the same recipe, trained only on the days the page already rates, each quarter judged by
   a model that had not seen it. Nothing is trained on the new days, because the page's two models were not. It passes if
   a. its picks fell sharply more often than the jumpiest stocks (95% interval above zero), and
   b. the page's four levels, by estimate, each fell more often than the level below. A level needs 30 stocks to
      count, and at least three levels must count.
2. Price signs, by the page's definitions, except the one for costing 50 cents or less. A step passes if in every
   half-year sharp falls were at least 1.3 times as common as on all these days, with at least 30 stocks.
3. Reported, but deciding nothing: how often these days ended in a sharp fall, next to the days already rated,
   and whether the rates the page shows today would be right for them.

A rating needs part 1 to pass, and must then show rates counted on these days. A sign's rate may be shown only if
its step passes. If part 1 fails, these stocks stay unrated. Nothing is tuned, and no other limit is tried.
Thin stocks that did not take off that day stay unrated either way: they are not tested here.
"""
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from ..storage import save_json
from . import events, filings, market, model
from .gone import FULL_DIR
from .higher import HIGH, LOW, SWINGS, named, steps_table

REFERENCE = Path(__file__).parents[1] / "check_reference_sudden.json"
JUMP = .2  # The page's "jumped in one day" sign.
LAST = "2026-10-30"
RANGES = ("low", "dear")
LEVELS = (0, .2, .3, .5)  # Where the page's four levels begin.


def prepare(folder=FULL_DIR):
    """Every day up to $20, marked `rated` if the page covers it today and `sudden` if this test is about it."""
    panel, m = events.panel(market.load(folder), max_price=HIGH, min_dollar_volume=0)
    panel.attrs.clear()
    row, column = m["Close"].index.get_indexer(panel.session), m["Close"].columns.get_indexer(panel.series)
    panel["today"] = (m["Close"] * m["Volume"]).to_numpy()[row, column]
    panel["range"] = np.where(panel.price.gt(LOW), "dear", "low")
    panel["rated"] = panel.dollar_volume.ge(events.MIN_DOLLAR_VOLUME)
    panel["sudden"] = panel.dollar_volume.lt(events.MIN_DOLLAR_VOLUME) & panel.today.ge(events.MIN_DOLLAR_VOLUME)
    keep = (panel.rated | panel.sudden) & (panel.price.le(LOW) | panel.prior_volatility.ge(SWINGS)) & panel.session.le(LAST) & panel.known
    return panel[keep & ~named(panel.ticker)].reset_index(drop=True)


def transfer(days, make=model.models):
    """Estimates for the sudden days, each quarter from models trained on earlier rated days only."""
    x, y, parts = model.inputs(days), days.reversal.astype(int), []
    rated, sudden = days.rated.to_numpy(), days.sudden.to_numpy()
    for quarter, train, test in model.splits(days.session):
        train, test = train & rated, test & sudden
        part = days.loc[test, ["session", "ticker", "score", "alert", "reversal", "return_10d"]].copy()
        part["quarter"], part["volatility_only"] = quarter, x.prior_volatility[test]
        low, high = x[train].quantile(.001), x[train].quantile(.999)
        for name, fitted in make().items():
            fitted.fit(x[train].clip(low, high, axis=1), y[train])
            part[name] = fitted.predict_proba(x[test].clip(low, high, axis=1))[:, 1]
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def levels(guesses):
    """What followed each of the page's levels, and whether each fell more often than the one below."""
    at = np.digitize(guesses.boosted, LEVELS[1:])
    rows = [{"from": floor, "days": int((at == i).sum()), "stocks": int(guesses.ticker[at == i].nunique()),
             "said": float(guesses.boosted[at == i].mean()), "fell": float(guesses.reversal[at == i].mean())}
            for i, floor in enumerate(LEVELS) if (at == i).any()]
    enough = [r["fell"] for r in rows if r["stocks"] >= filings.STOCKS]
    return rows, bool(len(enough) >= 3 and (np.diff(enough) > 0).all())


def _judge(path, kind):
    days = pd.read_parquet(path, filters=[("range", "==", kind)]).reset_index(drop=True)
    new, rated, guesses = days[days.sudden], days[days.rated], transfer(days)
    guesses.to_parquet(Path(path).with_name(f"sudden_{kind}.parquet"), index=False)
    fitted, (rows, rising) = model.evaluate(guesses), levels(guesses)
    lead = fitted["versus"]["boosted_minus_volatility_only"]
    return {"first": str(new.session.min().date()), "last": str(new.session.max().date()), "days": len(new), "stocks": int(new.ticker.nunique()),
            "fell": float(new.reversal.mean()), "fell_on_rated_days": float(rated.reversal.mean()),
            "lead": lead, "levels": rows, "model_passed": bool(lead["ci"][0] > 0 and rising),
            "steps": steps_table(new.reset_index(drop=True)), "model": fitted}


def evaluate(folder=FULL_DIR):
    path = Path(folder) / "sudden_days.parquet"
    prepare(folder).to_parquet(path, index=False)
    with ProcessPoolExecutor(max_workers=2, mp_context=get_context("spawn")) as pool:
        parts = {kind: pool.submit(_judge, path, kind) for kind in RANGES}
        result = {kind: part.result() for kind, part in parts.items()}
    save_json(Path(folder) / "sudden.json", result)
    return result


def _counts(days, tested):
    from ..check import ESTIMATES, _rate, steps
    if not all(rate["passed"] for name, rate in tested["steps"].items() if name == "jump 0.2") or not tested["model_passed"]:
        raise ValueError("Only what passed the test may be shown")
    passed = {}
    for name, rate in tested["steps"].items():
        passed.setdefault(name.split()[0], []).append(rate["passed"])
    reached = steps(days)
    bins, level, jumped = np.digitize(days.boosted, ESTIMATES[1:-1]), np.digitize(days.boosted, LEVELS[1:]), days["return"].ge(JUMP)
    result = {"all": _rate(days), "estimates": [_rate(days[bins == i]) for i in range(len(ESTIMATES) - 1)],
              # The model gives a calm stock that jumps too low an estimate, so jumps have their own counts, by the page's levels.
              "jumped": [_rate(days[jumped & (level == i)]) for i in range(len(LEVELS))],
              "signs": {name: [_rate(days[reached[name] == n]) if fine else None for n, fine in enumerate(steps_, 1)] for name, steps_ in passed.items()}}
    if min(r["stocks"] for r in result["estimates"] + result["jumped"]) < filings.STOCKS:
        raise ValueError("Too few stocks in a group to show its rate")
    return result


def count(folder=FULL_DIR, path=REFERENCE):
    """The numbers the page quotes for these stocks, on days the model had not seen."""
    folder = Path(folder)
    tested = json.loads((folder / "sudden.json").read_text(encoding="utf-8"))
    days = pd.read_parquet(folder / "sudden_days.parquet", filters=[("sudden", "==", True)])
    result = {}
    for kind in RANGES:
        guesses = pd.read_parquet(folder / f"sudden_{kind}.parquet", columns=["session", "ticker", "boosted"])
        own = days[days.range.eq(kind)].merge(guesses, on=["session", "ticker"], validate="one_to_one")
        result |= {"first": str(own.session.min().date()), "last": str(own.session.max().date()), kind: _counts(own, tested[kind])}
    save_json(path, result)
    return result
