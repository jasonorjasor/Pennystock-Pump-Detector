"""Do the warnings also work for stocks that cost $5 to $20?

The stock check stops at $5. In December 2026 the SEC described ten stocks pushed in chat groups, and most of
them collapsed from more than that. This tests whether the same check can be used up to $20. Written and
committed on 2026-12-25, before any result above $5 was seen. Known by then: how many stocks and days there are,
what the complaint says, and the closing prices of four of the ten stocks before they collapsed.

Days: a price above $5 and up to $20 as traded that day, the usual trading volume, and the usual ten-session
rule for a sharp fall. Prices include delisted companies (`gone.py`). Days with normal swings under 1% a day are
left out. Those are mostly blank-check companies and funds, and they would make any warning look good.
The ten stocks are left out of every count.

1. Price signs, as the page defines them, except the one for costing 50 cents or less. A step passes if in every
   half-year sharp falls were at least 1.3 times as common as on all these days, with at least 30 stocks.
2. The model: the same recipe, trained only on these days, each quarter judged by a model that had not seen it.
   It passes if its picks fell sharply more often than the jumpiest stocks (95% interval above zero), and if
   each of the page's groups of estimates with at least 30 stocks fell more often than the group below it.
   The frozen live model is not used or changed.
3. Four signs on days without a price sign, by the pass mark in `filings.py`, from July 2025 so that a year of
   prices is always known. Four signs, so each interval is 98.75% wide. Three are on the page already: new,
   lost 90%, doubled before. One is made from the ten stocks: `risen_new`, first traded less than a year ago and
   now at least 1.5 times its first close. It is judged on losing half within ten sessions, because that is what
   happened to those stocks.
4. Only then, the ten stocks: which signs and what estimate each had in the ten sessions before its collapse.
   Too few to prove anything, so this decides nothing.

A rating above $5 needs part 2 to pass. A single sign may be shown only if it passes by itself. Nothing is tuned,
and a sign that fails is not tried again with another definition. SEC filings and company reports were not
downloaded for stocks that were always above $5, so those signs are not tested here.
"""
import hashlib
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from ..storage import ROOT, save_json
from . import events, filings, forward, market, model, past
from .gone import FULL_DIR

LOW, HIGH, SWINGS, FROM, RISEN = events.MAX_PRICE, 20.0, .01, "2025-07-01", 1.5
MODEL_DIR = ROOT / "runs" / "higher_v1"
REFERENCE = Path(__file__).parents[1] / "check_reference_higher.json"
DOWNLOAD_BELOW = 30.0  # So a stock that falls by a third between two looks at the lists is still seen.
SHOWN = ("new", "doubled_before")  # The two background signs that passed.
NAMED = ("MSS", "CCTG", "MNDR", "MFI", "ORKT", "CUPR", "UFG", "VNTG", "NUTR", "TCGL")
# The collapse, or the day the SEC stopped trading. The other four came before the first saved price.
COLLAPSED = (("ORKT", "2024-10-24"), ("ORKT", "2025-01-17"), ("CUPR", "2025-08-15"), ("UFG", "2025-10-02"),
             ("VNTG", "2025-10-09"), ("NUTR.gone", "2025-10-08"), ("TCGL.gone", "2026-02-02"))
SIGNS = ("new", "lost_90", "doubled_before", "risen_new")
WIDE = {"quantiles": (.05 / 8, 1 - .05 / 8), "draws": 10_000}


def named(tickers):
    return tickers.str.split(r"[~.]", regex=True).str[0].isin(NAMED)


def halved(days, close):
    """Whether the stock closed at half its price or less within ten sessions. Only means something where `known`."""
    lowest = pd.concat([close.shift(-n) for n in range(1, events.HOLD + 1)]).groupby(level=0).min()
    row, column = close.index.get_indexer(days.session), close.columns.get_indexer(days.series)
    return lowest.to_numpy()[row, column] <= .5 * close.to_numpy()[row, column]


def rise(days, close):
    """Today's price against the first saved close, both adjusted for splits."""
    first = close.bfill().iloc[0]
    return days.close.to_numpy() / first.reindex(days.series).to_numpy()


def steps_table(days):
    """How often each step of each price sign was followed by a sharp fall, in every half-year."""
    from ..check import SIGNS as PRICE_SIGNS
    from ..check import steps
    half, result = filings._halves(days), {}
    usual = days.groupby(half).reversal.mean()
    for name, reached in steps(days).items():
        if name == "price":
            continue
        for step, edge in enumerate(PRICE_SIGNS[name][1], 1):
            rows = days[reached == step]
            by = rows.groupby(half[reached == step]).agg(fell=("reversal", "mean"), stocks=("ticker", "nunique")).reindex(usual.index)
            times = by.fell / usual
            result[f"{name} {edge}"] = {
                "days": len(rows), "stocks": int(rows.ticker.nunique()), "fell": float(rows.reversal.mean()),
                "times": [round(float(t), 2) for t in times], "fewest_stocks": int(by.stocks.fillna(0).min()),
                "passed": bool((times >= filings.RATIO).all() and (by.stocks.fillna(0) >= filings.STOCKS).all())}
    return result


def groups(days):
    """What followed each of the page's groups of estimates, and whether each fell more often than the one below."""
    from ..check import ESTIMATES
    at = np.digitize(days.boosted, ESTIMATES[1:-1])
    rows = [{"from": ESTIMATES[i], "days": int((at == i).sum()), "stocks": int(days.ticker[at == i].nunique()),
             "fell": float(days.reversal[at == i].mean())} for i in range(len(ESTIMATES) - 1) if (at == i).any()]
    enough = [r["fell"] for r in rows if r["stocks"] >= filings.STOCKS]
    return rows, bool(len(enough) > 1 and (np.diff(enough) > 0).all())


def prepare(folder=FULL_DIR):
    from ..check import steps
    long = market.load(folder)
    panel, m = events.panel(long, max_price=HIGH)
    panel.attrs.clear()
    keep = panel.price.gt(LOW) & panel.prior_volatility.ge(SWINGS)
    days = panel[keep].reset_index(drop=True)
    days["halved"], days["rise"] = halved(days, m["Close"]), rise(days, m["Close"])
    days["quiet"] = np.logical_and.reduce([reached == 0 for reached in steps(days).values()])
    guesses = model.walk_forward(days)
    days = days.merge(guesses[["session", "ticker", "boosted"]], on=["session", "ticker"], how="left", validate="one_to_one")
    days = past.price_signs(days, long).drop(columns=["listed", "year", "since", "doubled_on"])
    return days.assign(risen_new=days.new & days.rise.ge(RISEN)), guesses


def _judge(path, name):
    days = pd.read_parquet(path)
    days = days[days.known & days.session.ge(FROM) & ~named(days.ticker)]
    return filings.judge(days.assign(reversal=days.halved) if name == "risen_new" else days, name, WIDE)


def evaluate(folder=FULL_DIR):
    folder = Path(folder)
    days, guesses = prepare(folder)
    path = folder / "higher_days.parquet"
    days.to_parquet(path, index=False)
    known, guesses = days[days.known & ~named(days.ticker)], guesses[~named(guesses.ticker)]
    with ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn")) as pool:
        signs = {name: pool.submit(_judge, path, name) for name in SIGNS}
        signs = {name: part.result() for name, part in signs.items()}
    fitted, (rows, rising) = model.evaluate(guesses), groups(known[known.boosted.notna()])
    lead = fitted["versus"]["boosted_minus_volatility_only"]
    result = {"first": str(known.session.min().date()), "last": str(known.session.max().date()), "days": len(known),
              "stocks": int(known.ticker.nunique()), "fell": float(known.reversal.mean()), "halved": float(known.halved.mean()),
              "unknown_days": int((~days.known).sum()), "steps": steps_table(known), "signs": signs,
              "model": fitted, "groups": rows, "model_passed": bool(lead["ci"][0] > 0 and rising)}
    save_json(folder / "higher.json", result)
    return result


def before(folder=FULL_DIR):
    """Part 4: what was known in the ten sessions before each named stock collapsed."""
    from ..check import SIGNS as PRICE_SIGNS
    from ..check import steps
    days = pd.read_parquet(Path(folder) / "higher_days.parquet")
    result = []
    for ticker, day in COLLAPSED:
        rows = days[days.ticker.eq(ticker) & days.session.lt(day)]
        rows = rows[rows.session.ge(pd.Timestamp(day) - pd.offsets.BDay(10))]
        seen = [name for name, reached in steps(rows).items() if name in PRICE_SIGNS and (reached > 0).any()] if len(rows) else []
        result.append({"ticker": ticker, "collapsed": day, "days": len(rows), "price_signs": seen,
                       "signs": [name for name in SIGNS if len(rows) and rows[name].any()],
                       "highest_estimate": float(rows.boosted.max()) if rows.boosted.notna().any() else None})
    return result


def train(folder=FULL_DIR, target=MODEL_DIR):
    """Train the page's model for these stocks on every finished day. It has the same form as the frozen one, and its own folder."""
    import joblib
    target = Path(target)
    if (target / "model.joblib").exists():
        raise ValueError(f"{target} already holds a model")
    days = pd.read_parquet(Path(folder) / "higher_days.parquet")
    days = days[days.known]
    x = model.inputs(days)
    artifact = {"low": x.quantile(.001), "high": x.quantile(.999)}
    clipped = x.clip(artifact["low"], artifact["high"], axis=1)
    artifact["models"] = {"boosted": model.models()["boosted"].fit(clipped, days.reversal.astype(int))}
    artifact["probe"] = forward._rank_columns(forward._probe(), artifact)
    target.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, target / "model.joblib")
    save_json(target / "registration.json", {
        "model_sha256": hashlib.sha256((target / "model.joblib").read_bytes()).hexdigest(), "features": model.FEATURES,
        "trained_on": {"first": str(days.session.min().date()), "last": str(days.session.max().date()), "ticker_days": len(days)},
        "universe": f"Listed common stocks and ADRs above ${LOW:.0f} and up to ${HIGH:.0f}, with normal swings of at least {SWINGS:.0%} a day"})
    return forward.registration(target)


def count(folder=FULL_DIR, path=REFERENCE):
    """What followed each sign and each estimate, on days the model had not seen. The numbers the page quotes."""
    from ..check import ESTIMATES, _rate, steps
    from ..check import SIGNS as PRICE_SIGNS
    days = pd.read_parquet(Path(folder) / "higher_days.parquet")
    days = days[days.known & days.boosted.notna() & ~named(days.ticker)]
    result = {"first": str(days.session.min().date()), "last": str(days.session.max().date()), "all": _rate(days),
              "signs": {name: [_rate(days[reached == step]) for step in range(1, len(PRICE_SIGNS[name][1]) + 1)]
                        for name, reached in steps(days).items() if name != "price"}}
    bins, held = np.digitize(days.boosted, ESTIMATES[1:-1]), days[list(SHOWN)].sum(axis=1)
    result["estimates"] = plain = [_rate(days[bins == i]) for i in range(len(ESTIMATES) - 1)]

    def cell(n, i):
        rows = days[(held == n) & (bins == i)]
        # Too few stocks to count on their own, so the warning adds nothing there.
        return _rate(rows) if rows.ticker.nunique() >= filings.STOCKS else plain[i]
    result["background"] = {"calm": _rate(days[days.quiet]), "estimates": [[cell(n, i) for i in range(len(plain))] for n in (1, 2)],
                            "signs": {name: {"calm": _rate(days[days[name] & days.quiet]), "with_price_signs": _rate(days[days[name] & ~days.quiet])} for name in SHOWN}}
    save_json(path, result)
    return result


def load(folder=MODEL_DIR):
    """The second model, or None on a computer without it."""
    return forward.load(folder) if (Path(folder) / "model.joblib").exists() else None


def names(workspace):
    """Listed common stocks that the live test does not download, but the page may rate."""
    from ..discovery import read_registry
    state = read_registry(workspace)
    kinds = {r["symbol"]: r["security_type"] for r in state["identities"]}
    seen = max(r["as_of"] for r in state["observations"])
    return sorted(r["ticker"] for r in state["observations"] if r["as_of"] == seen and kinds.get(r["ticker"]) in market.COMMON
                  and forward.DOWNLOAD_BELOW < (r.get("latest_price") or 0) <= DOWNLOAD_BELOW)
