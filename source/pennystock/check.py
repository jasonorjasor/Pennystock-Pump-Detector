"""Look one stock up before buying it: what stands out, and how often similar stocks fell sharply.

The estimate comes from the frozen live-test model, which is only read here. Every percentage is a
count from past days, stored in `check_reference.json`, and never a promise about this stock. Finding
nothing is reported as "no warning signs found", because it does not mean a stock is safe.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .calendar import completed_session, sessions_between
from .lab import MARKET_DIR, events, forward, market
from .pipeline import validate_ticker
from .storage import DEFAULT_WORKSPACE, save_json

REFERENCE = Path(__file__).with_name("check_reference.json")
OLDEST = 5  # Sessions. Older prices say nothing about buying now.
ESTIMATES = [0, .1, .2, .3, .4, .5, .6, .7, 1]
LEVELS = [(.5, "Very high risk"), (.3, "High risk"), (.2, "Raised risk"), (0, "No warning signs found")]


OUTSIDE = {"price": "costs more than $5", "volume": "trades less than $250,000 on a typical day, so selling it could be hard",
           "listing": "is not in the lists of ordinary shares on U.S. exchanges. It may be a fund, or trade over the counter, where many pump-and-dump schemes happen"}


def _run_up(rows):
    """Change over six sessions, up to and including the last one."""
    return (1 + rows.return_5d) * (1 + rows["return"]) - 1


# Each sign: how to measure it, where its steps begin, and how to say it. Only the highest step
# reached counts. In each of five half-years, every step was followed by sharp falls at least 1.3
# times as often as usual, and most by 1.6 times or more. Light trading and a recent alert were
# tried and left out, because they made little difference.
SIGNS = {
    "run_up": (_run_up, [.3, .5, 1], lambda v: f"Already up {v:.0%} in six trading days"),
    "jump": (lambda r: r["return"], [.2], lambda v: f"Jumped {v:.0%} in one day"),
    "volume": (lambda r: r.vol_ratio, [5, 10], lambda v: f"Trading volume is {v:,.0f} times normal"),
    "swings": (lambda r: r.prior_volatility, [.08, .15], lambda v: f"Wild price swings, around {v:.0%} a day"),
    "crash": (lambda r: -r.return_20d, [.3, .5], lambda v: f"Lost {v:.0%} of its value in about a month"),
    "split": (lambda r: r.recent_reverse_split, [1], lambda v: "Merged its shares recently (a reverse split), which lifts the price on paper only"),
    "price": (lambda r: -r.price, [-.5], lambda v: f"Costs 50 cents a share or less (${-v:.2f})"),
}


def steps(rows):
    """{sign: step reached}, 0 when a sign is absent."""
    return {name: np.searchsorted(edges, measure(rows).fillna(-np.inf), side="right") for name, (measure, edges, _) in SIGNS.items()}


def _rate(rows):
    return {"days": len(rows), "stocks": int(rows.ticker.nunique()), "fell": round(float(rows.reversal.mean()), 4),
            "higher": round(float(rows.return_10d.gt(0).mean()), 4)}


def build_reference(folder=MARKET_DIR, workspace=DEFAULT_WORKSPACE, path=REFERENCE):
    """Count what followed each sign and each model estimate, on days the model had not seen."""
    from .discovery import read_registry
    panel = pd.read_parquet(Path(folder) / "panel.parquet")
    estimates = pd.read_parquet(Path(folder) / "predictions.parquet", columns=["session", "ticker", "boosted"])
    days = panel[panel.known].merge(estimates, on=["session", "ticker"], validate="one_to_one")
    result = {"first": str(days.session.min().date()), "last": str(days.session.max().date()), "all": _rate(days), "signs": {}}
    for name, reached in steps(days).items():
        result["signs"][name] = [_rate(days[reached == step]) for step in range(1, len(SIGNS[name][1]) + 1)]
    bins = np.digitize(days.boosted, ESTIMATES[1:-1])
    result["estimates"] = [_rate(days[bins == i]) for i in range(len(ESTIMATES) - 1)]
    flags = pd.DataFrame(read_registry(workspace)["observations"])[["ticker", "as_of", "listing_deficiency"]]
    listed = days.merge(flags.assign(session=pd.to_datetime(flags.as_of)), on=["ticker", "session"])
    flagged = listed.listing_deficiency.astype(bool)
    result["listing"] = _rate(listed[flagged]) | {"others_fell": _rate(listed[~flagged])["fell"], "first": str(listed.session.min().date())}
    save_json(path, result)
    return {"state": "complete", "days": len(days), "path": str(path)}


def reference():
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


def listings(workspace=DEFAULT_WORKSPACE):
    """{ticker: latest exchange listing record}, or nothing on a computer without discovery data."""
    from .discovery import read_registry
    return {r["symbol"]: r for r in read_registry(workspace)["identities"]}


def check_many(tickers, bars, model=None, listed=None, now=None):
    """{ticker: what stands out on its latest finished trading day}, from prices already downloaded."""
    past, day = reference(), completed_session(now=now)
    found = {}
    for ticker in tickers:
        listing = (listed or {}).get(ticker)
        found[ticker] = {"ticker": ticker, "company": listing["issuer"] if listing else None, "due": str(day.date()), "usual": past["all"]["fell"],
                         "on_exchange": bool(listing) if listed else None, "signs": [], "similar": None, "state": "no_prices"}
    if not len(bars):
        return found
    # Bars cut off by `repair` are on another price scale, so the chart leaves them out.
    for ticker, own in events.repair(bars)[0].groupby("ticker"):
        if ticker in found:
            found[ticker] |= {"closes": own[["date", "Close"]].tail(65).reset_index(drop=True), "state": "too_little_history"}
    rows, _ = events.panel(bars, max_price=np.inf, min_dollar_volume=0)
    last = rows[rows.ticker.isin(found)].groupby("ticker").tail(1).set_index("ticker", drop=False)
    if last.empty:
        return found
    estimates = forward._rank_columns(last, model).boosted if model is not None else None
    for name, reached in steps(last).items():
        measure, _, words = SIGNS[name]
        for ticker, value, step in zip(last.index, measure(last), reached):
            if step:
                found[ticker]["signs"].append({"sign": name, "text": words(float(value))} | past["signs"][name][step - 1])
    for ticker, session, price, dollars in zip(last.index, last.session, last.price, last.dollar_volume):
        result, listing = found[ticker], (listed or {}).get(ticker)
        behind = sessions_between(session, day)[1:]
        result |= {"session": str(session.date()), "price": float(price), "missing": [str(d.date()) for d in behind]}
        if len(behind) > OLDEST:
            result |= {"state": "old_prices", "signs": []}
            continue
        if listing and listing["listing_deficiency"]:
            result["signs"].append({"sign": "listing", "text": "The exchange lists it as not meeting its rules"} | past["listing"])
        result["signs"].sort(key=lambda s: -s["fell"])
        reason = "price" if price > events.MAX_PRICE else "volume" if dollars < events.MIN_DOLLAR_VOLUME else \
            "listing" if result["on_exchange"] is False else None
        if reason:
            result |= {"state": "not_covered", "reason": reason}
            continue
        result["state"] = "checked"
        if estimates is not None:
            result["estimate"] = judged = float(estimates[ticker])
            result["similar"] = past["estimates"][int(np.digitize(judged, ESTIMATES[1:-1]))]
        else:
            # Without the model, the strongest single sign decides.
            judged = max((s["fell"] for s in result["signs"]), default=0)
        level = next(words for floor, words in LEVELS if judged >= floor)
        result["level"] = "Some warning signs" if level == LEVELS[-1][1] and result["signs"] else level
    return found


def check(ticker, model=None, listed=None, now=None, fetch=market.fetch_bars):
    """`check_many` for one stock, with its prices downloaded now."""
    ticker = ticker.strip().lstrip("$").upper()
    validate_ticker(ticker)
    day = completed_session(now=now)
    bars, _ = fetch([ticker], str((day - forward.HISTORY).date()), str((day + pd.Timedelta(days=1)).date()), sleep=lambda seconds: None)
    return check_many([ticker], bars, model, listed, now)[ticker]


def tools():
    """The frozen model and the listings, whichever of them this computer has."""
    return forward.load() if (forward.FORWARD_DIR / "model.joblib").exists() else None, listings()


def look_up(ticker):
    return check(ticker, *tools())


def message(result):
    """One plain sentence for each outcome."""
    name = result["ticker"]
    if result["state"] == "no_prices":
        return f"No prices found for {name}. Check the spelling. It may also be delisted, or trade where Yahoo has no data."
    if result["state"] == "too_little_history":
        return f"{name} has too few complete trading days to judge. Very new or rarely traded stocks deserve extra care."
    if result["state"] == "old_prices":
        return f"The last complete prices for {name} are from {result['session']}. It may be halted or delisted."
    if result["state"] == "not_covered":
        return f"{name} {OUTSIDE[result['reason']]}. This check was not tested on stocks like that, so it gives no rating."
    overall = f"For penny stocks overall it is {result['usual']:.0%}."
    if result["similar"]:
        return f"Stocks that looked like {name} fell sharply {result['similar']['fell']:.0%} of the time. {overall}"
    if result["signs"]:
        return f"Its strongest sign was followed by a sharp fall {result['signs'][0]['fell']:.0%} of the time. {overall}"
    return f"Penny stocks overall still fell sharply {result['usual']:.0%} of the time."


def text(result):
    """The whole answer for a terminal."""
    lines = [f"{result['ticker']}  {result['company'] or ''}".rstrip()]
    if result["state"] == "checked":
        lines.append(f"{result['level'].upper()} (prices through {result['session']})")
    lines.append(message(result))
    rated = result["state"] == "checked"
    lines += [f"  - {s['text']}." + (f" Fell sharply after this: {s['fell']:.0%}" if rated else "") for s in result["signs"]]
    if result.get("missing"):
        lines.append(f"No complete prices yet for: {', '.join(result['missing'])}")
    return "\n".join([*lines, "This is not financial advice, and no warning signs does not mean safe."])
