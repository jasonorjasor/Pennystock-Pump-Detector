"""Do filings with the SEC warn of a sharp fall before the price shows it?

The rules below were written and committed before any filing was downloaded.

A filing counts from the session after its filing date, so a buyer could have known about it. The
main comparison uses quiet days only: days when the stock check finds no warning sign in the price.
A sign passes when all four of these hold:

1. Enough cases: at least 30 stocks on quiet days in every half-year.
2. Early: on quiet days, sharp falls are at least 1.3 times as common with the sign as without it,
   and more common in every half-year.
3. More than jumpiness: still more common than on quiet days without the sign, from the same month
   and the same fiftieth of price swings.
4. More than the model knows: the same, against days the price-only model ranked in the same fiftieth.

For 3 and 4 the whole interval must be above zero, by stock and by time, and at least 80% of the
sign's days must have similar days to compare with. Six signs are tested, so
each interval is 99.2% wide instead of 95%. Separately, a model with filings must beat the same
model without them on both the AUC (by at least 0.005) and the number of sharp falls it picks.

Added after the results were seen, and not part of any pass mark: `AGES`, which asks whether the
risk fades as a filing gets older.
"""
import gzip
import json
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from ..calendar import sessions_between
from ..storage import atomic_text, save_json
from . import MARKET_DIR, model, replicate

FIRST, SITE = "2023Q3", "https://www.sec.gov/"  # A year before the first rated day.
NEW_SHARES = ("424B1", "424B4", "424B5")
# Each sign: the forms, how many sessions they count for, and how many filings it takes.
SIGNS = {
    "selling": (NEW_SHARES, 10, 1),
    "resale": (("424B3", "424B7"), 10, 1),
    "registered": (("S-1", "S-1/A", "F-1", "F-1/A"), 30, 1),
    "shelf": (("S-3", "S-3/A", "S-3ASR", "F-3", "F-3/A", "F-3ASR"), 60, 1),
    "serial": (NEW_SHARES, 250, 3),
    "late": (("NT 10-K", "NT 10-Q", "NT 20-F"), 30, 1),
}
RATIO, STOCKS, AUC_GAIN, GROUPS, COVERED = 1.3, 30, .005, 50, .8
AGES = ((0, 30), (30, 60), (60, 90), (90, 150))  # Sessions since the filing.
WIDE = {"quantiles": (.05 / 12, 1 - .05 / 12), "draws": 10_000}


def _get(url, contact):
    request = urllib.request.Request(url, headers={"User-Agent": f"penny stock research {contact}", "Accept-Encoding": "identity"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def read_index(raw, ciks=None):
    """One quarterly index: `CIK|Company Name|Form Type|Date Filed|Filename` below a dashed line."""
    lines = raw.decode("latin-1").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("-----")) + 1
    rows = [(int(p[0]), p[2].strip(), p[3]) for p in (line.split("|") for line in lines[start:]) if len(p) == 5 and (ciks is None or int(p[0]) in ciks)]
    table = pd.DataFrame(rows, columns=["cik", "form", "filed"])
    table["filed"] = pd.to_datetime(table.filed)
    return table


def download(contact, tickers, through, folder=MARKET_DIR, get=_get, sleep=time.sleep):
    """The SEC's company list and one filing index per quarter. Finished files are not asked for again.

    The SEC asks automated tools for a contact address. It is sent with each request and never saved.
    The first refusal ends the run, because asking again would be ignoring it.
    """
    def ask(path):
        if "@" not in (contact or ""):
            raise ValueError("The SEC asks for a contact email. Set SEC_CONTACT to the address you want to send it.")
        return get(SITE + path, contact)

    folder = Path(folder) / "filings"
    folder.mkdir(parents=True, exist_ok=True)
    names = folder / "companies.json"
    if not names.exists():
        listed = {row["ticker"].upper(): int(row["cik_str"]) for row in json.loads(ask("files/company_tickers.json")).values()}
        atomic_text(names, json.dumps({t: listed[t.replace(".", "-")] for t in sorted(tickers) if t.replace(".", "-") in listed}))
    ciks = set(json.loads(names.read_text(encoding="utf-8")).values())
    fetched = 0
    for quarter in pd.period_range(FIRST, pd.Timestamp(through).to_period("Q"), freq="Q"):
        path = folder / f"{quarter}.parquet"
        if path.exists():
            continue
        sleep(1)
        table = read_index(gzip.decompress(ask(f"Archives/edgar/full-index/{quarter.year}/QTR{quarter.quarter}/master.gz")), ciks)
        temporary = path.with_suffix(".partial")
        table.to_parquet(temporary, index=False)
        temporary.replace(path)
        fetched += 1
    return {"state": "complete", "downloaded": fetched, "companies": len(ciks)}


def load(folder=MARKET_DIR):
    """One row per filing, by ticker."""
    folder = Path(folder) / "filings"
    companies = json.loads((folder / "companies.json").read_text(encoding="utf-8"))
    rows = pd.concat([pd.read_parquet(p) for p in sorted(folder.glob("*.parquet"))], ignore_index=True)
    return pd.DataFrame({"ticker": list(companies), "cik": list(companies.values())}).merge(rows, on="cik")


def attach(days, filings, same_day=False, signs=SIGNS, age=0):
    """Add one column per sign, using only filings dated before each session.

    Days before a company's first filing are dropped: with no match at the SEC, "no filing" is unknown.
    `same_day` also counts filings dated that session, some of which came after the close. `age` moves
    every window that many sessions into the past.
    """
    grid = sessions_between(filings.filed.min(), days.session.max())
    known = grid.searchsorted(filings.filed, side="left" if same_day else "right")
    tickers = pd.Index(np.sort(filings.ticker.unique()))
    column = tickers.get_indexer(filings.ticker)
    first = pd.Series(known).groupby(filings.ticker.to_numpy()).min()
    out = days[days.ticker.isin(tickers)]
    row, place = grid.get_indexer(out.session), tickers.get_indexer(out.ticker)
    counts = {}
    for name, (forms, window, needed) in signs.items():
        use = filings.form.isin(forms).to_numpy() & (known < len(grid))
        # Several filings of one kind on one day are one event.
        event = np.zeros((len(grid) + 1, len(tickers)))
        event[known[use] + 1, column[use]] = 1
        total = event.cumsum(axis=0)
        end = np.maximum(row + 1 - age, 0)
        counts[name] = total[end, place] - total[np.maximum(end - window, 0), place] >= needed
    out = out.assign(**counts)
    return out[row >= out.ticker.map(first).to_numpy()].reset_index(drop=True)


def _halves(days):
    return days.session.dt.year.astype(str) + np.where(days.session.dt.month <= 6, " first half", " second half")


def _matched(quiet, name, group, wide=WIDE):
    """Extra sharp falls on days with the sign, against similar quiet days without it.

    Tenths were too coarse: a made-up sign that only marked the jumpiest stocks passed.
    """
    days = replicate.prepare(quiet.assign(alert=quiet[name], reversal=quiet.reversal.astype(float)))
    days["tenth"] = days.groupby("month")[group].rank(pct=True).mul(GROUPS).clip(upper=GROUPS - .001).astype(int)
    pairs = replicate.matched_excess(days)
    ci, covered = replicate.widest(pairs, "excess", **wide), len(pairs) / max(int(days.alert.sum()), 1)
    return {"gap": float(pairs.excess.mean()), "ci": ci, "days": len(pairs), "covered": covered, "above_zero": ci[0] > 0 and covered >= COVERED}


def judge(days, name, wide=WIDE):
    """Measure one sign. `days` needs `quiet`, and `boosted` where the price-only model has an estimate."""
    quiet = days[days.quiet]
    with_sign, without = quiet[quiet[name]], quiet[~quiet[name]]
    halves = pd.DataFrame({"with": with_sign.groupby(_halves(with_sign)).reversal.mean(), "without": without.groupby(_halves(without)).reversal.mean(),
                           "stocks": with_sign.groupby(_halves(with_sign)).ticker.nunique()})
    flagged = days[days[name]]
    result = {"days": len(flagged), "stocks": int(flagged.ticker.nunique()), "fell": float(flagged.reversal.mean()),
              "others_fell": float(days[~days[name]].reversal.mean()), "price_already_warned": float(1 - flagged.quiet.mean()),
              "quiet": {"days": len(with_sign), "stocks": int(with_sign.ticker.nunique()), "fell": float(with_sign.reversal.mean()),
                        "others_fell": float(without.reversal.mean())},
              "by_half": {k: {"fell": float(r["with"]), "others_fell": float(r["without"]), "stocks": 0 if np.isnan(r.stocks) else int(r.stocks)}
                          for k, r in halves.iterrows()},
              "like_swings": _matched(quiet, name, "prior_volatility", wide), "like_model": _matched(quiet[quiet.boosted.notna()], name, "boosted", wide)}
    passed = {"enough": bool(halves.stocks.fillna(0).min() >= STOCKS),
              "early": bool(result["quiet"]["fell"] >= RATIO * result["quiet"]["others_fell"] and (halves["with"] > halves["without"]).all()),
              "beyond_swings": result["like_swings"]["above_zero"], "beyond_model": result["like_model"]["above_zero"]}
    return result | {"passed": passed, "useful": all(passed.values())}


def compare_models(days):
    """The same model with and without filings: trained on the same days, judged on the same unseen days."""
    days = days[days.known].reset_index(drop=True)
    price, target, parts = model.inputs(days), days.reversal.astype(int), []
    inputs = {"price": price, "filings": price.join(days[list(SIGNS)].astype(float))}
    for _, train, test in model.splits(days.session):
        part = days.loc[test, ["session", "ticker", "alert", "reversal"]].copy()
        for name, x in inputs.items():
            low, high = x[train].quantile(.001), x[train].quantile(.999)
            if name == "filings":  # Rare 0/1 columns must not be clipped away.
                low[list(SIGNS)], high[list(SIGNS)] = 0, 1
            fitted = model.models()["boosted"].fit(x[train].clip(low, high, axis=1), target[train])
            part[name] = fitted.predict_proba(x[test].clip(low, high, axis=1))[:, 1]
        parts.append(part)
    unseen = pd.concat(parts, ignore_index=True)
    auc = {name: model.daily_auc(unseen, name) for name in inputs}
    hits = {name: model.picks(unseen, name).groupby("session").reversal.agg(["sum", "size"]) for name in inputs}
    size = hits["price"]["size"].mean()
    result = {"days": len(unseen)} | {name: {"auc": float(auc[name].mean()), "fell": float(hits[name]["sum"].sum() / hits[name]["size"].sum())} for name in inputs}
    for label, gap in (("auc_gap", auc["filings"] - auc["price"]), ("fell_gap", (hits["filings"]["sum"] - hits["price"]["sum"]) / size)):
        table = gap.astype(float).rename("gap").reset_index()
        table["block"] = pd.factorize(table.session, sort=True)[0] // replicate.BLOCK
        result[label] = {"gap": float(table.gap.mean()), "ci": replicate.interval(table, "gap", "block")}
    result["useful"] = result["auc_gap"]["gap"] >= AUC_GAIN and result["auc_gap"]["ci"][0] > 0 and result["fell_gap"]["ci"][0] > 0
    return result


def prepare(folder=MARKET_DIR, same_day=False):
    """Every finished ticker-day with its filing signs, the model's estimate and whether price was quiet."""
    from ..check import steps
    folder = Path(folder)
    panel, estimates = pd.read_parquet(folder / "panel.parquet"), pd.read_parquet(folder / "predictions.parquet", columns=["session", "ticker", "boosted"])
    days = panel[panel.known].merge(estimates, on=["session", "ticker"], how="left", validate="one_to_one")
    days["quiet"] = np.logical_and.reduce([reached == 0 for reached in steps(days).values()])
    return attach(days, load(folder), same_day)


def by_age(days, filings, name):
    """The same comparison with older filings. A warning about timing would fade; one about the company would not."""
    quiet, rows = days[days.quiet & days.boosted.notna()].drop(columns=list(SIGNS)), []
    for start, end in AGES:
        aged = attach(quiet, filings, signs={name: (SIGNS[name][0], end - start, 1)}, age=start)
        rows.append({"from": start, "to": end, "fell": float(aged[aged[name]].reversal.mean())} | _matched(aged, name, "boosted"))
    return rows


def _part(folder, name):
    days = prepare(folder)
    if name == "model":
        return compare_models(days)
    if name in SIGNS:
        found = judge(days, name)
        return found | {"by_age": by_age(days, load(folder), name)} if found["useful"] else found
    quiet = days[days.quiet]
    return {"first": str(days.session.min().date()), "last": str(days.session.max().date()), "days": len(days), "stocks": int(days.ticker.nunique()),
            "fell": float(days.reversal.mean()), "quiet_days": len(quiet), "quiet_fell": float(quiet.reversal.mean())}


def evaluate(folder=MARKET_DIR):
    # Separate processes, because no part needs another's result.
    with ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn")) as pool:
        parts = {name: pool.submit(_part, folder, name) for name in ("model", *SIGNS, "covered")}
        parts = {name: part.result() for name, part in parts.items()}
    result = parts["covered"] | {"signs": {name: parts[name] for name in SIGNS}, "model": parts["model"]}
    save_json(Path(folder) / "filings.json", result)
    return result
