"""The stock check page: every rating worked out once a day, saved as files, and a local server.

A rating uses finished trading days only, so it does not change until the next close. That is why the
page (in `web/`) reads saved files and needs no server of its own. Prices are kept in a separate file,
because ratings may be shared but Yahoo's prices may not. The pretend trades in `trades.json` are prices too.
"""
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd

from . import background, check, reports, sec
from .calendar import completed_session, sessions_between
from .discovery import read_registry
from .lab import forward, higher, market, sudden
from .storage import DEFAULT_WORKSPACE, ROOT, atomic_text, writer_lock
from .tracker import halts

RATINGS, SITE, DEMO = ROOT / "runs" / "ratings", ROOT / "web" / "dist", ROOT / "web" / "demo"
FILES = ("ratings.json", "prices.json")
SERVED = (*FILES, "trades.json")  # Written by `lab reference`, not by the daily run.
SHOWN = 65  # Sessions in the price chart.
REASONS = {"price": "costs more than this check covers. It was only tested on stocks at $20 or less, so it gives no rating.",
           "gone": "is no longer in the lists of U.S. exchange stocks. It may have been delisted, or changed its symbol."}


def _slim(result):
    """One stock as the page reads it."""
    kept = {k: result[k] for k in ("company", "state", "level", "session", "missing") if result.get(k) not in (None, [])}
    kept |= {k: result[k] for k in ("cik", "year", "reported", "similar_past", "dear", "caution", "sudden", "jumped") if k in result} | ({"merged": True} if result.get("merged") else {})
    kept["message"] = check.message(result)
    if result["similar"]:
        kept |= {"fell": result["similar"]["fell"], "higher": result["similar"]["higher"]}
    kept["signs"] = [{"text": s["text"]} | ({"fell": s["fell"], "usual": s.get("others_fell", result["usual"])} if "fell" in s else {})
                     | {k: s[k] for k in ("against", "note") if k in s}
                     | ({"pitch": True} if s["sign"] in check.PITCH else {}) for s in result["signs"]]
    return kept


def _others(state, names):
    """{ticker: [company, reason]} for listed shares the check leaves out."""
    seen = pd.DataFrame(state["observations"])[["ticker", "as_of"]].groupby("ticker").as_of.max()
    latest = seen.max()
    return {r["symbol"]: [r["issuer"], "gone" if seen.get(r["symbol"], "") < latest else "price"]
            for r in state["identities"] if r["symbol"] not in names}


def _read(folder, name):
    path = Path(folder) / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def above_five():
    """The usual rate for stocks from $5 to $20, and what it was counted on."""
    past = check.reference(higher.REFERENCE)
    return {"usual": past["all"]["fell"]} | {k: past["all"][k] for k in ("days", "stocks")} | {k: past[k] for k in ("first", "last")}


def suddenly():
    """The same for normally quiet stocks on the day they got busy, in both price ranges."""
    past = check.reference(sudden.REFERENCE)
    return {k: past[k] for k in ("first", "last")} | {kind: {"usual": past[kind]["all"]["fell"]} | {k: past[kind]["all"][k] for k in ("days", "stocks")} for kind in sudden.RANGES}


def rising(found, session):
    """The riskiest stocks that went up lately. One that already crashed is no use to somebody about to buy."""
    def up(stock):
        names = {s["sign"] for s in stock["signs"]}
        return bool(names & check.PITCH) and "crash" not in names
    worst = {t: r["similar"]["fell"] for t, r in found.items() if r["state"] == "checked" and r["session"] >= session and r["similar"] and up(r) and r["similar"]["fell"] >= .5}
    return sorted(worst, key=lambda t: (-worst[t], -found[t].get("estimate", 0), t))[:6]


def widen(bars, names, day, workspace=DEFAULT_WORKSPACE, fetch=market.fetch_bars):
    """Add the stocks the live test does not download. If that fails, the others are still rated, and these keep their last rating for a few days."""
    more = []
    try:
        more = sorted(set(higher.names(workspace)) - set(names))
        added, failed = fetch(more, str((day - forward.HISTORY).date()), str((day + pd.Timedelta(days=1)).date())) if more else ([], [])
        state = f"{len(more)} more stocks, {len(failed)} parts failed"
    except Exception as exc:
        added, state = [], f"failed ({type(exc).__name__}: {exc})"
    return pd.concat([bars, added], ignore_index=True) if len(added) else bars, sorted({*names, *more}), {"above_five": state}


def save(bars, names, model, state, folder=RATINGS, now=None, filed=None, year=None, stopped=None, reported=None, second=None):
    """Rate every stock and replace the page's files. One whose prices did not arrive keeps its last rating for a few days.

    `stopped` is what `halts.current` returned. None means the list could not be read, and the page says so.
    """
    day, past = completed_session(now=now), check.reference()
    listed = {r["symbol"]: r for r in state["identities"]}
    found = check.check_many(names, bars, model, listed, now, filed, year, reported, second)
    stocks = {t: _slim(r) for t, r in found.items()}
    closes = {t: dict(zip(r["closes"].date.dt.strftime("%Y-%m-%d"), r["closes"].Close.round(4))) for t, r in found.items() if "closes" in r}
    before, prices = (_read(folder, name) for name in FILES)
    recent = str(sessions_between(day - pd.Timedelta(days=30), day)[-check.OLDEST - 1].date())
    for ticker, old in before.get("stocks", {}).items():
        if stocks.get(ticker, {}).get("state") == "no_prices" and old.get("session", "") >= recent:
            stocks[ticker] = old
            closes[ticker] = dict(zip(prices["sessions"], prices["closes"].get(ticker, [])))
    sessions = [str(d.date()) for d in sessions_between(day - pd.Timedelta(days=120), day)[-SHOWN:]]
    # The day most ratings are from. Late in the evening only some stocks may have the newest prices.
    dates = [r["session"] for r in stocks.values() if r["state"] == "checked"]
    if not dates:
        raise RuntimeError("No prices arrived, so nothing was changed. Yahoo may be limiting downloads; try again in an hour.")
    usual_day = max(set(dates), key=lambda d: (dates.count(d), d))
    ratings = {"session": usual_day, "usual": past["all"]["fell"], "rated": sum(r["state"] == "checked" for r in stocks.values()),
               "past": {k: past["all"][k] for k in ("days", "stocks")} | {k: past[k] for k in ("first", "last")},
               "dear": above_five(), "sudden": suddenly(), "doubling": past["doubling"], "riskiest": rising(found, usual_day),
               "filings_through": filed["through"] if filed else None,
               "reports_through": reported["through"] if reported else None,
               "halts": None if stopped is None else {"checked": pd.Timestamp(now or pd.Timestamp.now("UTC")).isoformat(timespec="minutes"), "stopped": stopped},
               "stocks": stocks, "others": _others(state, stocks), "reasons": REASONS}
    chart = {"sessions": sessions, "closes": {t: [c.get(d) for d in sessions] for t, c in closes.items()}}
    with writer_lock(folder):
        for name, data in zip(FILES, (ratings, chart)):
            atomic_text(Path(folder) / name, json.dumps(data, separators=(",", ":"), allow_nan=False))
    return {"state": "complete", "session": usual_day, "rated": ratings["rated"], "stocks": len(stocks)}


def saved_halt(ticker, folder=RATINGS):
    """A stop in trading from the last daily run, with the day it was read, or None."""
    read = _read(folder, FILES[0]).get("halts") or {"stopped": {}}
    return read["stopped"][ticker] | {"checked": read["checked"][:10]} if ticker in read["stopped"] else None


def extras(bars, day, workspace=DEFAULT_WORKSPACE, folder=RATINGS, fetch=market.fetch_bars):
    """Everything the page adds to prices: filings, company reports, the past year and trading halts. Losing one never costs the others."""
    asked, filed = sec.update(day, sec.beside(workspace)), sec.recent(day, sec.beside(workspace))
    try:
        year, state = background.update(bars, day, folder, fetch), "updated"
    except Exception as exc:
        year, state = None, f"failed ({type(exc).__name__}: {exc})"
    news = reports.update(sec.beside(workspace))
    try:
        reported = reports.recent(day, sec.beside(workspace))
    except Exception as exc:
        reported, news = None, f"failed ({type(exc).__name__}: {exc})"
    stopped = halts.current()
    return {"filed": filed, "reported": reported, "year": year, "stopped": stopped}, {"filings": asked, "reports": news, "past_year": state, "halts": "unavailable" if stopped is None else len(stopped)}


def refresh(workspace=DEFAULT_WORKSPACE, folder=RATINGS, fetch=market.fetch_bars):
    """Download prices now and rate everything."""
    if not read_registry(workspace)["observations"]:
        raise FileNotFoundError("This computer has no list of stocks yet. Run `python observatory.py discover` first, "
                                "or see the page with made-up companies: python observatory.py page --demo")
    day, names = completed_session(), forward.universe(workspace)
    bars, failed = fetch(names, str((day - forward.HISTORY).date()), str((day + pd.Timedelta(days=1)).date()))
    bars, names, wider = widen(bars, names, day, workspace, fetch)
    model, _ = check.tools()
    added, status = extras(bars, day, workspace, folder, fetch)
    return save(bars, names, model, read_registry(workspace), folder, second=higher.load(), **added) | {"chunks_failed": len(failed)} | wider | status


class _Handler(SimpleHTTPRequestHandler):
    # Windows can report scripts as plain text, which browsers refuse to run.
    extensions_map = SimpleHTTPRequestHandler.extensions_map | {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}

    def __init__(self, *args, ratings, **kwargs):
        self.ratings = Path(ratings)
        super().__init__(*args, **kwargs)

    def translate_path(self, path):
        folder, _, name = urlsplit(path).path.rpartition("/")
        return str(self.ratings / name) if folder == "/data" and name in SERVED else super().translate_path(path)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *args):
        pass


def server(port=8600, site=SITE, ratings=RATINGS):
    """Reachable from this computer only."""
    return ThreadingHTTPServer(("127.0.0.1", port), partial(_Handler, directory=str(site), ratings=ratings))


def command(port=8600, update=False, no_open=False, demo=False, export=None):
    if export:
        from . import online
        return {"state": "exported", "folder": str(export)} | online.export(export)
    if not (SITE / "index.html").exists():
        raise FileNotFoundError("The page is not built yet. Run: npm --prefix web ci, then: npm --prefix web run build")
    if not demo and (update or not (RATINGS / FILES[0]).exists()):
        print("Downloading prices and rating every stock. This takes a few minutes.", flush=True)
        print(refresh(), flush=True)
    with server(port, ratings=DEMO if demo else RATINGS) as running:
        address = f"http://127.0.0.1:{running.server_port}"
        print(f"The stock check is at {address}. Press Ctrl+C to stop.", flush=True)
        if not no_open:
            import webbrowser
            webbrowser.open(address)
        try:
            running.serve_forever()
        except KeyboardInterrupt:
            pass
    return {"state": "stopped"}
