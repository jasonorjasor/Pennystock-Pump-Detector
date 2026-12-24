"""Recent SEC filings for the stock check: one request a day, and only if a contact address is set.

The SEC asks automated tools for a contact email. Put yours in `runs/filings/contact.txt`. It is sent
to the SEC with each request, stays on this computer, and never appears in an error or a saved result.
Without it nothing is requested, and the check says that filings were not looked at.

Only the two signs that passed `lab filings` are used, with the same forms, window and timing.
"""
import gzip
import json
import re
import time
from pathlib import Path

import pandas as pd

from .calendar import sessions_between
from .lab import filings
from .storage import DEFAULT_WORKSPACE, atomic_text, save_json

SHOWN = ("registered", "late")
WINDOW = 30  # Sessions, for both signs.
COMPANIES_LAST = 30  # Days before the company list is asked for again.
OLDEST = 5  # Sessions. With older filings than this, the check says it did not look.


def beside(workspace=DEFAULT_WORKSPACE):
    """Filings live next to the workspace, so a test workspace has no address and can never send a request."""
    return Path(workspace).parent / "filings"


def contact(folder):
    path = Path(folder) / "contact.txt"
    found = path.read_text(encoding="utf-8-sig").strip() if path.exists() else ""
    return found if re.fullmatch(r"[^\s@]+@[^\s@]+", found) else None


def _status(folder):
    path = Path(folder) / "status.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"asked": None, "companies": None, "quarters": {}}


def _span(day):
    """The sessions whose filing dates count on `day`: the thirty before it, never `day` itself."""
    return sessions_between(day - pd.Timedelta(days=90), day)[-WINDOW - 1:-1]


def _unfinished(status, quarter):
    """A quarter's list is only complete when it was saved after the quarter ended."""
    return status["quarters"][quarter]["saved"] <= str(pd.Period(quarter).end_time.date())


def _wanted(status, day, today):
    """What to ask for: whatever is missing, or else the one file most in need of an update."""
    span = _span(day)
    quarters = [str(q) for q in pd.period_range(span[0].to_period("Q"), span[-1].to_period("Q"), freq="Q")]
    missing = ["companies"] * (not status["companies"]) + [q for q in quarters if q not in status["quarters"]]
    if missing:
        return missing
    ended = [q for q in quarters if str(pd.Period(q).end_time.date()) < today and _unfinished(status, q)]
    old_list = pd.Timestamp(today) - pd.Timestamp(status["companies"]) > pd.Timedelta(days=COMPANIES_LAST)
    return (ended + ["companies"] * old_list + [quarters[-1]])[:1]


def update(day, folder, get=filings._get, sleep=time.sleep, today=None):
    """Bring the filings up to date. The first run needs up to three requests; after that it is one a day.

    The day is marked as used before asking, so a refusal or a rerun never leads to a second try.
    """
    folder, who = Path(folder), contact(folder)
    if not who:
        return "not set up"
    today, status = str(today or pd.Timestamp.now("America/New_York").date()), _status(folder)
    if status["asked"] == today:
        return "already asked today"
    folder.mkdir(parents=True, exist_ok=True)
    wanted = _wanted(status, day, today)
    save_json(folder / "status.json", status := status | {"asked": today})
    forms = {form for name in SHOWN for form in filings.SIGNS[name][0]}
    for number, name in enumerate(wanted):
        if number:
            sleep(1)
        try:
            if name == "companies":
                rows = json.loads(get(f"{filings.SITE}files/company_tickers.json", who)).values()
                atomic_text(folder / "companies.json", json.dumps({r["ticker"].upper(): int(r["cik_str"]) for r in rows}))
                status["companies"] = today
            else:
                quarter = pd.Period(name)
                url = f"{filings.SITE}Archives/edgar/full-index/{quarter.year}/QTR{quarter.quarter}/master.gz"
                table = filings.read_index(gzip.decompress(get(url, who)))
                temporary = folder / f"{name}.partial"
                table[table.form.isin(forms)].to_parquet(temporary, index=False)
                temporary.replace(folder / f"{name}.parquet")
                status["quarters"][name] = {"saved": today, "through": str(table.filed.max().date())}
        except Exception as exc:
            # The type and code only: a message could repeat the request, and with it the address.
            return f"failed ({type(exc).__name__} {getattr(exc, 'code', '')})".replace(" )", ")")
        save_json(folder / "status.json", status)
    return "updated"


def recent(day, folder):
    """{"through": last date covered, "stocks": {ticker: {"cik": number, sign: latest filing date}}}, or None if too old or missing."""
    folder, status, span = Path(folder), _status(folder), _span(day)
    quarters = sorted(q for q in status["quarters"] if q >= str(span[0].to_period("Q")))
    if not status["companies"] or not quarters:
        return None
    # An earlier list that stops short leaves a gap, so nothing after it counts as covered.
    gaps = [q for q in quarters[:-1] if _unfinished(status, q)]
    through = min(status["quarters"][(gaps + quarters)[0 if gaps else -1]]["through"], str(span[-1].date()))
    if through < str(span[-OLDEST].date()) or quarters[0] != str(span[0].to_period("Q")):
        return None
    table = pd.concat([pd.read_parquet(folder / f"{q}.parquet") for q in quarters], ignore_index=True)
    table = table[(table.filed >= span[0]) & (table.filed < day)]
    latest = {name: table[table.form.isin(filings.SIGNS[name][0])].groupby("cik").filed.max().to_dict() for name in SHOWN}
    companies = json.loads((folder / "companies.json").read_text(encoding="utf-8"))
    # The SEC writes share classes as BRK-B, the exchanges as BRK.B.
    return {"through": through, "stocks": {t.replace("-", "."): {"cik": cik} | {n: str(latest[n][cik].date()) for n in SHOWN if cik in latest[n]}
                                           for t, cik in companies.items()}}
