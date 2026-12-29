"""Look one stock up before buying it: what stands out, and how often similar stocks fell sharply.

The estimate comes from the frozen live-test model, which is only read here. Every percentage is a
count from past days, stored in `check_reference.json`, and never a promise about this stock. Finding
nothing is reported as "no warning signs found", because it does not mean a stock is safe.

Stocks above $5 and up to $20 have their own model and their own counts, from `lab/higher.py`. Only the
signs that passed there are named for them.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import background, doubling, reports, sec
from .calendar import completed_session, sessions_between
from .lab import MARKET_DIR, events, forward, higher, market, sudden
from .pipeline import validate_ticker
from .storage import DEFAULT_WORKSPACE, save_json

REFERENCE = Path(__file__).with_name("check_reference.json")
OLDEST = 5  # Sessions. Older prices say nothing about buying now.
ESTIMATES = [0, .1, .2, .3, .4, .5, .6, .7, 1]
LEVELS = [(.5, "Very high risk"), (.3, "High risk"), (.2, "Raised risk"), (0, "No warning signs found")]


OUTSIDE = {"price": "costs more than $20", "still": "barely moves from day to day", "volume": "trades less than $250,000 on a typical day, so selling it could be hard",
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
    "crash": (lambda r: -r.return_20d, [.3, .5], lambda v: f"Lost {background._share(v)} of its value in about a month"),
    "split": (lambda r: r.recent_reverse_split, [1], lambda v: "Merged its shares recently (a reverse split), which lifts the price on paper only"),
    "price": (lambda r: -r.price, [-.5], lambda v: f"Costs 50 cents a share or less (${-v:.2f})"),
}

PITCH = {"run_up", "jump"}  # The signs a promoter would show off.

# Filings with the SEC, tested in `lab/filings.py`. The risk hardly fades with age, hence the note.
# Three signs from the past year, tested in `lab/past.py`, are worded in `background.py`.
# Two from company reports, tested in `lab/statements.py`, are worded in `reports.py`.
FILED = {
    "registered": "Filed to put more shares up for sale ({})",
    "late": "Told the SEC a financial report would be late ({})",
}
NOTE = "Signs from its past and its filings mark a riskier kind of stock, not a fall about to happen."
CAUTION = ("A low number does not clear a new stock. In December 2026 the SEC described new stocks being pushed in chat groups. We could check six that cost more than $5, "
           "and four showed no price warning right before they collapsed or trading was stopped. "
           "That says nothing about this company, only about how little a calm price proves.")
AGAINST = {"listing": "other stocks in the same months", "calm": "other stocks whose price looked calm"}


def steps(rows):
    """{sign: step reached}, 0 when a sign is absent."""
    return {name: np.searchsorted(edges, measure(rows).fillna(-np.inf), side="right") for name, (measure, edges, _) in SIGNS.items()}


def _rate(rows):
    return {"days": len(rows), "stocks": int(rows.ticker.nunique()), "fell": round(float(rows.reversal.mean()), 4),
            "higher": round(float(rows.return_10d.gt(0).mean()), 4)}


def build_reference(folder=MARKET_DIR, workspace=DEFAULT_WORKSPACE, path=REFERENCE, trades=doubling.TRADES):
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
    ready = all((Path(folder) / name).exists() for name in ("filings", "earlier", "statements"))
    result["background"] = _background_rates(days, folder) if ready else reference()["background"]
    result["doubling"] = doubling.build(days, _run_up(days), folder, trades)
    save_json(path, result)
    return {"state": "complete", "days": len(days), "path": str(path)}


def _how_many(signs):
    """How many separate warnings a stock's background holds. 

    Two filings of the kinds used count once. Low cash and many new shares count only together: one of
    them alone barely changed how often similar stocks fell, so it is named but does not raise the rating.
    """
    return sum(name in signs for name in background.SIGNS) + any(name in signs for name in FILED) + all(name in signs for name in reports.SIGNS)


def _background_rates(days, folder):
    """The model sees recent prices only, so days with a warning in the stock's past or filings get their own counts."""
    from .lab import filings, past, statements
    days = days.assign(calm=np.logical_and.reduce([reached == 0 for reached in steps(days).values()]))
    days = past.attach(days, past.history(folder), filings.load(folder))
    # With numbers as late as the page gets them. An unknown number is not a warning.
    days = statements.attach(days, statements.published(statements.flags(statements.load(folder))), statements.companies(folder))
    days = days.assign(**{name: days[name].fillna(False).astype(bool) for name in reports.SIGNS})
    names = (*background.SIGNS, *FILED, *reports.SIGNS)
    held = days[list(background.SIGNS)].sum(axis=1) + days[list(FILED)].any(axis=1) + days[list(reports.SIGNS)].all(axis=1)
    bins = np.digitize(days.boosted, ESTIMATES[1:-1])
    return {"calm": _rate(days[days.calm]),
            "estimates": [[_rate(days[(held.clip(upper=2) == n) & (bins == i)]) for i in range(len(ESTIMATES) - 1)] for n in (1, 2)],
            "signs": {name: {"calm": _rate(days[days[name] & days.calm]), "with_price_signs": _rate(days[days[name] & ~days.calm])} for name in names}}


def reference(path=REFERENCE):
    return json.loads(path.read_text(encoding="utf-8"))


def listings(workspace=DEFAULT_WORKSPACE):
    """{ticker: latest exchange listing record}, or nothing on a computer without discovery data."""
    from .discovery import read_registry
    return {r["symbol"]: r for r in read_registry(workspace)["identities"]}


def _background_signs(ticker, filed, histories, reported, past, calm):
    """A background sign's record depends on whether the price already warns, so the matching one is quoted."""
    own = filed["stocks"].get(ticker, {}) if filed else {}
    dates = {name: pd.Timestamp(own[name]) for name in FILED if name in own}
    said = histories.get(ticker, {}) | {name: FILED[name].format(f"{date:%B} {date.day}") for name, date in dates.items()}
    said |= reported["stocks"].get(ticker, {}) if reported else {}
    compared = {"others_fell": past["calm"]["fell"], "against": AGAINST["calm"]} if calm else {}
    return [{"sign": name, "text": text, "note": NOTE} | past["signs"][name]["calm" if calm else "with_price_signs"] | compared for name, text in said.items()]


def check_many(tickers, bars, model=None, listed=None, now=None, filed=None, year=None, reported=None, second=None):
    """{ticker: what stands out on its latest finished trading day}, from prices already downloaded.

    `filed` is what `sec.recent` returns. A stock without a `cik` in the answer had no filings checked.
    `year` holds a year of prices. Stocks marked `year` in the answer had that year looked at.
    `reported` is what `reports.recent` returns. Stocks marked `reported` had recent numbers.
    `second` is the model for stocks above $5, which are marked `dear`.
    A normally quiet stock that suddenly trades heavily is marked `sudden` and has its own counts (`lab/sudden.py`).
    """
    usual_past, dear_past, busy_past, day = reference(), reference(higher.REFERENCE), reference(sudden.REFERENCE), completed_session(now=now)
    found = {}
    for ticker in tickers:
        listing = (listed or {}).get(ticker)
        found[ticker] = {"ticker": ticker, "company": listing["issuer"] if listing else None, "due": str(day.date()), "usual": usual_past["all"]["fell"],
                         "on_exchange": bool(listing) if listed else None, "signs": [], "similar": None, "state": "no_prices"}
        if filed and ticker in filed["stocks"]:
            found[ticker]["cik"] = filed["stocks"][ticker]["cik"]
    if not len(bars):
        return found
    # Bars cut off by `repair` are on another price scale, so the chart leaves them out.
    for ticker, own in events.repair(bars)[0].groupby("ticker"):
        if ticker in found:
            shown = own.tail(65)
            # A reverse split after the first day shown rescales the prices before it.
            merged = bool(shown["Stock Splits"].iloc[1:].between(0, 1, inclusive="neither").any())
            # Yahoo repeats the last price on days without a trade, such as every day of a halt.
            found[ticker] |= {"closes": shown.loc[shown.Volume > 0, ["date", "Close"]].reset_index(drop=True), "merged": merged, "state": "too_little_history"}
    rows, m = events.panel(bars, max_price=np.inf, min_dollar_volume=0)
    last = rows[rows.ticker.isin(found)].groupby("ticker").tail(1).set_index("ticker", drop=False)
    if last.empty:
        return found
    dear = last[last.price.gt(higher.LOW) & last.price.le(higher.HIGH)]
    estimates = {} if model is None else forward._rank_columns(last.drop(dear.index), model).boosted.to_dict() if len(dear) < len(last) else {}
    if second is not None and len(dear):
        estimates |= forward._rank_columns(dear, second).boosted.to_dict()
    for ticker in dear.index:
        found[ticker] |= {"dear": True, "usual": dear_past["all"]["fell"]}
    today = (m["Close"] * m["Volume"]).to_numpy()[m["Close"].index.get_indexer(last.session), m["Close"].columns.get_indexer(last.series)]
    awake = last.index[last.dollar_volume.lt(events.MIN_DOLLAR_VOLUME) & (today >= events.MIN_DOLLAR_VOLUME) & last.price.le(higher.HIGH)
                       & (last.price.le(higher.LOW) | last.prior_volatility.ge(higher.SWINGS)) & np.array([found[t]["on_exchange"] is not False for t in last.index])
                       & np.array([len(sessions_between(s, day)) - 1 <= OLDEST for s in last.session])]
    pasts = {t: dear_past if t in dear.index else usual_past for t in last.index} | {t: busy_past["dear" if t in dear.index else "low"] for t in awake}
    for ticker in awake:
        found[ticker] |= {"sudden": True, "usual": pasts[ticker]["all"]["fell"]}
    histories = background.signs(last, year, day) if year is not None else {}
    for name, reached in steps(last).items():
        measure, _, words = SIGNS[name]
        for ticker, value, step in zip(last.index, measure(last), reached):
            if step:
                # A sign that was not tested, or did not pass, on days like this one is named without a rate.
                rate = pasts[ticker]["signs"].get(name)
                found[ticker]["signs"].append({"sign": name, "text": words(float(value))} | (rate[step - 1] or {} if rate else {}))
    for ticker, session, price, dollars, swings in zip(last.index, last.session, last.price, last.dollar_volume, last.prior_volatility):
        result, listing = found[ticker], (listed or {}).get(ticker)
        above = ticker in dear.index
        past, busy = dear_past if above else usual_past, ticker in awake
        behind = sessions_between(session, day)[1:]
        result |= {"session": str(session.date()), "price": float(price), "missing": [str(d.date()) for d in behind]}
        if len(behind) > OLDEST:
            result |= {"state": "old_prices", "signs": []}
            continue
        own = {ticker: {name: said for name, said in histories.get(ticker, {}).items() if not above or name in higher.SHOWN}}
        # Filings and reports were only tested on stocks at $5 or less.
        older_signs = _background_signs(ticker, None if above else filed, own, None if above else reported, past["background"], calm=not result["signs"])
        if ticker in histories:
            result["year"] = True
        if not above and reported and ticker in reported["stocks"]:
            result["reported"] = True
        if not above and listing and listing["listing_deficiency"]:
            result["signs"].append({"sign": "listing", "text": "The exchange lists it as not meeting its rules", "against": AGAINST["listing"]} | past["listing"])
        result["signs"] += older_signs
        if busy:
            # Only the price signs were tested on such days.
            result["signs"] = [s if s["sign"] in SIGNS else {k: s[k] for k in ("sign", "text")} for s in result["signs"]]
        result["signs"].sort(key=lambda s: -s.get("fell", 0))
        reason = "price" if price > higher.HIGH else "volume" if dollars < events.MIN_DOLLAR_VOLUME and not busy else \
            "listing" if result["on_exchange"] is False else "still" if above and not swings >= higher.SWINGS else None
        if reason:
            result |= {"state": "not_covered", "reason": reason}
            continue
        result["state"] = "checked"
        if above and any(s["sign"] == "new" for s in older_signs):
            result["caution"] = CAUTION
        if ticker in estimates:
            result["estimate"] = judged = float(estimates[ticker])
            at = int(np.digitize(judged, ESTIMATES[1:-1]))
            result["similar"] = pasts[ticker]["estimates"][at]
            if busy:
                counted = pasts[ticker]["jumped"][int(np.digitize(judged, sudden.LEVELS[1:]))]
                if any(s["sign"] == "jump" for s in result["signs"]) and counted["fell"] > result["similar"]["fell"]:
                    result |= {"similar": counted, "jumped": True}
                    judged = max(judged, counted["fell"])
            elif held := min(_how_many({s["sign"] for s in older_signs}), 2):
                counted = past["background"]["estimates"][held - 1][at]
                # Among the riskiest stocks the past adds nothing, and a warning must never lower a count.
                if counted["fell"] > result["similar"]["fell"]:
                    result |= {"similar": counted, "similar_past": held}
                judged = max(judged, counted["fell"])
        else:
            # Without the model, the strongest single sign decides.
            judged = max((s.get("fell", 0) for s in result["signs"]), default=0)
        level = next(words for floor, words in LEVELS if judged >= floor)
        result["level"] = "Some warning signs" if level == LEVELS[-1][1] and result["signs"] else level
    return found


def check(ticker, model=None, listed=None, now=None, fetch=market.fetch_bars, filed=None, reported=None, second=None):
    """`check_many` for one stock, with its prices downloaded now."""
    ticker = ticker.strip().lstrip("$").upper()
    validate_ticker(ticker)
    day = completed_session(now=now)
    year, _ = fetch([ticker], str((day - background.KEPT).date()), str((day + pd.Timedelta(days=1)).date()), sleep=lambda seconds: None)
    bars = year[year.date >= day - forward.HISTORY].reset_index(drop=True) if len(year) else year
    return check_many([ticker], bars, model, listed, now, filed, year if len(year) else None, reported, second)[ticker]


def tools():
    """The frozen model and the listings, whichever of them this computer has."""
    return forward.load() if (forward.FORWARD_DIR / "model.joblib").exists() else None, listings()


def look_up(ticker):
    from .page import saved_halt
    day, folder = completed_session(), sec.beside()
    result = check(ticker, *tools(), filed=sec.recent(day, folder), reported=reports.recent(day, folder), second=higher.load())
    return result | {"halt": saved_halt(result["ticker"])}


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
    kind = "stocks from $5 to $20" if result.get("dear") else "penny stocks"
    if result.get("sudden"):
        kind = f"quiet {kind} that suddenly got busy"
    overall = f"For {kind} overall it is {result['usual']:.0%}."
    if result["similar"]:
        also = {0: "", 1: " and had a warning in their past or filings", 2: " and had two or more warnings in their past or filings"}[result.get("similar_past", 0)]
        if result.get("dear"):
            also = also.replace(" or filings", "")
        if result.get("jumped"):
            also = " and had just jumped"
        return f"Stocks that looked like {name}{also} fell sharply {result['similar']['fell']:.0%} of the time. {overall}"
    if result["signs"] and "fell" in result["signs"][0]:
        return f"Its strongest sign was followed by a sharp fall {result['signs'][0]['fell']:.0%} of the time. {overall}"
    return f"{kind[0].upper()}{kind[1:]} overall still fell sharply {result['usual']:.0%} of the time."


def text(result):
    """The whole answer for a terminal."""
    lines = [f"{result['ticker']}  {result['company'] or ''}".rstrip()]
    if halt := result.get("halt"):
        lines.append(f"TRADING IS STOPPED. On {halt['since']}, {halt['why']}. Until it starts again, nobody can sell it on an exchange. This was still true on {halt['checked']}.")
    if result["state"] == "checked":
        lines.append(f"{result['level'].upper()} (prices through {result['session']})")
    lines.append(message(result))
    if "caution" in result:
        lines.append(result["caution"])
    rated = result["state"] == "checked"
    lines += [f"  - {s['text']}." + (f" Fell sharply after this: {s['fell']:.0%}" if rated and "fell" in s else "") for s in result["signs"]]
    if result.get("missing"):
        lines.append(f"No complete prices yet for: {', '.join(result['missing'])}")
    if rated and result.get("sudden"):
        lines.append("It is normally quiet. Its past, filings and reports did not change the rating, because they were not tested on days like this.")
    elif rated and result.get("dear"):
        lines.append("Its SEC filings and reports were not used, because those signs were only tested on stocks at $5 or less.")
    elif rated and "cik" not in result:
        lines.append("Its SEC filings were not checked.")
    if rated and "year" not in result:
        lines.append("Its past year was not checked.")
    if rated and not result.get("dear") and not result.get("sudden") and "reported" not in result:
        lines.append("No recent numbers for its cash or share count.")
    return "\n".join([*lines, "This is not financial advice, and no warning signs does not mean safe."])
