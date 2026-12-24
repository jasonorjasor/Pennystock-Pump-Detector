"""Nasdaq trading halts. The feed allows one request a minute, so history fills in slowly."""
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from http.client import HTTPException
from urllib.request import Request, urlopen

import pandas as pd

from .sources import USER_AGENT, SourceError, iso

FEED = "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts&haltdate={day:%m%d%Y}"
NOW = "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"  # Today, and every halt still in force.
SPACING = 61
NS = "{http://www.nasdaqtrader.com/}"
# Codes from nasdaqtrader.com/Trader.aspx?id=TradeHaltCodes
VOLATILITY = {"LUDP", "LUDS", "M"}
# Halts that can last. Pauses of a few minutes and new listings are left out.
WHY = {"H10": "The SEC suspended trading in it",
       "T12": "The exchange stopped trading in it and asked the company for more information",
       "H4": "The exchange stopped trading in it because the company broke its listing rules",
       "H9": "The exchange stopped trading in it because the company is behind on its required reports",
       "H11": "Trading in it was stopped for regulatory reasons",
       "T6": "The exchange stopped trading in it because of extraordinary market activity",
       "T1": "Trading in it was stopped until the company releases news",
       "T2": "Trading in it was stopped while the company releases news"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS halts (
    ticker TEXT NOT NULL, day TEXT NOT NULL, time TEXT NOT NULL, reason TEXT NOT NULL, market TEXT,
    resumed_day TEXT, resumed_time TEXT, PRIMARY KEY (ticker, day, time)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS halt_days (day TEXT PRIMARY KEY, halts INTEGER NOT NULL, collected_at TEXT NOT NULL);
"""


def _day(text):
    if not text:
        return None
    month, day, year = map(int, text.split("/"))
    return date(year, month, day).isoformat()


def parse(xml):
    try:
        items = ET.fromstring(xml).iter("item")
    except ET.ParseError as exc:
        raise SourceError(f"Unreadable halt feed: {exc}") from exc
    def value(item, name):
        return (item.findtext(NS + name) or "").strip()
    rows = []
    for item in items:
        rows.append({"ticker": value(item, "IssueSymbol"), "day": _day(value(item, "HaltDate")), "time": value(item, "HaltTime").split()[0],
                     "reason": value(item, "ReasonCode"), "market": value(item, "Mkt") or value(item, "Market"),
                     "resumed_day": _day(value(item, "ResumptionDate")), "resumed_time": value(item, "ResumptionTradeTime") or None})
    return rows


def fetch(day):
    try:
        with urlopen(Request(FEED.format(day=day), headers={"User-Agent": USER_AGENT}), timeout=30) as response:
            return parse(response.read())
    except OSError as exc:
        raise SourceError(f"{type(exc).__name__}: {exc}") from exc


def stopped(rows):
    """{ticker: {"since": day, "why": words}} for stocks whose latest halt has no end yet."""
    latest = {}
    for row in sorted(rows, key=lambda r: (r["day"], r["time"])):
        latest[row["ticker"]] = row
    return {t: {"since": r["day"], "why": WHY[r["reason"]]} for t, r in sorted(latest.items()) if r["reason"] in WHY and not r["resumed_day"]}


def current(get=None):
    """Stocks nobody can trade right now, or None if the list could not be read. Ask at most once a minute."""
    try:
        if get:
            return stopped(parse(get()))
        with urlopen(Request(NOW, headers={"User-Agent": USER_AGENT}), timeout=30) as response:
            return stopped(parse(response.read()))
    except (OSError, HTTPException, SourceError, ValueError, IndexError):
        return None


def evidence(store, panel):
    """How often a volatility pause hit alert days and ordinary days, on collected sessions only."""
    store.db.executescript(SCHEMA)
    collected = pd.to_datetime([r["day"] for r in store.rows("SELECT day FROM halt_days")])
    days = panel[panel.session.isin(collected)]
    if not days.alert.any() or days.alert.all():
        return None
    marks = ",".join("?" * len(VOLATILITY))
    paused = {(r["ticker"], pd.Timestamp(r["day"])) for r in
              store.rows(f"SELECT DISTINCT ticker, day FROM halts WHERE reason IN ({marks})", sorted(VOLATILITY))}
    hit = pd.Series([key in paused for key in zip(days.ticker, days.session)], index=days.index)
    done = days.alert & days.known
    return {"sessions": int(days.session.nunique()), "first": str(days.session.min().date()), "last": str(days.session.max().date()),
            "alert_days": int(days.alert.sum()), "alert_paused": float(hit[days.alert].mean()), "ordinary_paused": float(hit[~days.alert].mean()),
            "finished_paused": int((done & hit).sum()),
            "reversal_paused": float(days.reversal[done & hit].mean()) if (done & hit).any() else None,
            "reversal_not_paused": float(days.reversal[done & ~hit].mean()) if (done & ~hit).any() else None}


def collect_halts(store, sessions, limit=None, fetch_day=fetch, sleep=time.sleep):
    """Newest missing sessions first. Each finished day is saved before the next request."""
    store.db.executescript(SCHEMA)
    have = {r["day"] for r in store.rows("SELECT day FROM halt_days")}
    missing = [d for d in sorted(sessions, reverse=True) if str(pd.Timestamp(d).date()) not in have]
    todo, failed = missing[:limit], {}
    for number, session in enumerate(todo):
        if number:
            sleep(SPACING)
        day = pd.Timestamp(session)
        try:
            rows = [r for r in fetch_day(day) if r["day"] == str(day.date())]
        except (SourceError, ValueError, IndexError) as exc:
            failed[str(day.date())] = str(exc)[:200]
            continue
        with store.db:
            store.db.executemany("INSERT OR REPLACE INTO halts VALUES (:ticker,:day,:time,:reason,:market,:resumed_day,:resumed_time)", rows)
            store.db.execute("INSERT OR REPLACE INTO halt_days VALUES (?,?,?)",
                             (str(day.date()), len(rows), iso(datetime.now(timezone.utc))))
    return {"days_added": len(todo) - len(failed), "days_left": len(missing) - len(todo) + len(failed), "failed": failed}
