"""Cash and share counts from company reports, for the stock check: one file from the SEC each quarter.

These are the two signs that passed `lab statements`, read and dated by the same code. The file is about
100 MB, comes out just after a quarter ends, and is deleted once its numbers are saved. It is only asked
for with the contact address described in `sec.py`.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .lab import filings, statements
from .sec import contact
from .storage import save_json

SIGNS = ("cash_short", "more_shares")
AGAIN = 7  # Days before a file that could not be fetched is asked for again.
KEPT = 4  # Quarters read. Older numbers would be out of date anyway.


def _path(folder, quarter):
    return Path(folder) / f"reports_{quarter}.parquet"


def add(raw, quarter, folder):
    """Save the numbers of every listed company from one of the SEC's files."""
    ciks = set(json.loads((Path(folder) / "companies.json").read_text(encoding="utf-8")).values())
    temporary = _path(folder, quarter).with_suffix(".partial")
    statements.reports(statements.read(raw, ciks)).to_parquet(temporary, index=False)
    temporary.replace(_path(folder, quarter))


def update(folder, get=filings._get, today=None):
    """Fetch the newest quarter's file once it is out, and never the same one twice."""
    folder, who = Path(folder), contact(folder)
    if not who:
        return "not set up"
    if not (folder / "companies.json").exists():
        return "waiting for the company list"
    today = pd.Timestamp(today or pd.Timestamp.now("America/New_York").date())
    quarter = (today - statements.LATE).to_period("Q") - 1
    if _path(folder, quarter).exists():
        return "up to date"
    tried = folder / "reports.json"
    last = json.loads(tried.read_text(encoding="utf-8")) if tried.exists() else {}
    if last.get("quarter") == str(quarter) and today < pd.Timestamp(last["asked"]) + pd.Timedelta(days=AGAIN):
        return f"asked on {last['asked']}, waiting"
    # Marked before asking, so an error or a rerun never leads to a second request.
    save_json(tried, {"quarter": str(quarter), "asked": str(today.date())})
    raw = folder / "reports.zip"
    try:
        raw.write_bytes(get(filings.SITE + statements.PAGE.format(quarter.year, quarter.quarter), who))
        add(raw, quarter, folder)
    except Exception as exc:
        # The type and code only: a message could repeat the request, and with it the address.
        return f"failed ({type(exc).__name__} {getattr(exc, 'code', '')})".replace(" )", ")")
    finally:
        raw.unlink(missing_ok=True)
    return "updated"


def _words(name, row):
    if name == "cash_short":
        left = "less than a month" if row.months < 1 else "about a month" if row.months < 1.5 else f"about {row.months:.0f} months"
        return f"Had cash for {left} at the pace it was spending ({row.period:%B %Y})"
    times = "more than 10" if row.growth > 10 else f"{np.floor(row.growth * 10 + 1e-9) / 10:.1f}"
    return f"Had {times} times as many shares as a year before ({row.period:%B %Y})"


def recent(day, folder):
    """{"through": last filing date covered, "stocks": {ticker: {sign: words}}}, or None without files.

    A company is left out when neither number is known and recent, because that is not the same as fine.
    """
    folder = Path(folder)
    files = sorted(folder.glob("reports_*.parquet"))[-KEPT:]
    if not files or not (folder / "companies.json").exists():
        return None
    table = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    # The lab found the newest number of each kind for past days. This does the same for one day.
    table = table[table.filed < day].sort_values(["filed", "period"], kind="stable").reset_index(drop=True)
    flagged, known = statements.flags(table), {}
    for name in SIGNS:
        own = flagged[flagged[name].notna()]
        own = own[own.period.eq(own.groupby("cik").period.cummax())].drop_duplicates("cik", keep="last")
        for at, row in own[day - own.period <= statements.FRESH].iterrows():
            known.setdefault(row.cik, {}).update({name: _words(name, table.loc[at])} if row[name] else {})
    companies = json.loads((folder / "companies.json").read_text(encoding="utf-8"))
    through = pd.Period(files[-1].stem.split("_")[1]).end_time.date()
    return {"through": str(through), "stocks": {t.replace("-", "."): known[cik] for t, cik in companies.items() if cik in known}}
