"""Two and a half years of daily bars for every listed common stock. Resumable."""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..storage import DEFAULT_WORKSPACE, ROOT, atomic_text
from . import MARKET_DIR

START, CHUNK, THREADS = "2024-06-03", 100, 6
COMMON = ("common_share", "ADR/ADS")
FIELDS = ["Open", "High", "Low", "Close", "Volume", "Stock Splits"]


def listed_symbols(workspace=DEFAULT_WORKSPACE):
    """Every common stock seen in any discovery run, so names delisted since September stay in."""
    state = json.loads((Path(workspace) / "candidates.json").read_text(encoding="utf-8"))
    return sorted({row["symbol"] for row in state["identities"] if row["security_type"] in COMMON})


def tidy(raw):
    """Provider output (field, ticker columns) to one row per ticker and session."""
    long = raw.stack(level=1, future_stack=True).rename_axis(["date", "ticker"]).reset_index()
    for field in FIELDS:
        if field not in long:
            long[field] = 0.0 if field == "Stock Splits" else np.nan
    long = long.dropna(subset=["Close"])
    long["date"] = pd.to_datetime(long.date).dt.tz_localize(None).dt.normalize()
    return long[["ticker", "date", *FIELDS]].astype({f: "float64" for f in FIELDS}).reset_index(drop=True)


def _provider(symbols, start, end):
    import yfinance as yf
    cache = ROOT / "runs" / ".yfinance_cache"
    cache.mkdir(parents=True, exist_ok=True)
    yf.set_tz_cache_location(str(cache))
    names = {s.replace(".", "-"): s for s in symbols}
    raw = yf.download(list(names), start=start, end=end, auto_adjust=True, actions=True, progress=False,
                      timeout=45, threads=THREADS, group_by="column")
    return tidy(raw.rename(columns=names, level=1)) if raw is not None and not raw.empty else pd.DataFrame()


def _patient(fetch, chunk, start, end, sleep):
    """One chunk with two retries. Returns the rows, or an empty frame and the last error."""
    error = "no rows returned"
    for attempt in range(3):
        if attempt:
            sleep(15 * attempt)
        try:
            frame = fetch(chunk, start, end)
        except Exception as exc:  # noqa: BLE001 - reported, then retried
            error = f"{type(exc).__name__}: {exc}"
            continue
        if len(frame):
            return frame, None
    return pd.DataFrame(), error


def fetch_bars(symbols, start, end, fetch=_provider, sleep=time.sleep):
    """Recent bars for many symbols, held in memory. Failed chunks are listed, not raised."""
    frames, failed = [], []
    for i in range(0, len(symbols), CHUNK):
        frame, error = _patient(fetch, symbols[i:i + CHUNK], start, end, sleep)
        frames.append(frame)
        if error:
            failed.append({"chunk": i // CHUNK, "error": error})
    return (pd.concat(frames, ignore_index=True) if any(map(len, frames)) else pd.DataFrame()), failed


def download(end, symbols=None, start=START, folder=MARKET_DIR, fetch=_provider, sleep=time.sleep):
    """Save one parquet file per hundred symbols. Finished chunks are skipped on a rerun."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    symbols = symbols or listed_symbols()
    plan = {"start": start, "end": str(end), "chunk": CHUNK, "symbols": symbols}
    path = folder / "plan.json"
    if path.exists() and json.loads(path.read_text(encoding="utf-8")) != plan:
        raise ValueError(f"{folder} holds a different download; use another folder")
    atomic_text(path, json.dumps(plan))
    chunks = [symbols[i:i + CHUNK] for i in range(0, len(symbols), CHUNK)]
    failed = []
    for number, chunk in enumerate(chunks):
        target = folder / f"bars_{number:03d}.parquet"
        if target.exists():
            continue
        frame, error = _patient(fetch, chunk, start, end, sleep)
        if frame.empty:
            failed.append({"chunk": number, "error": error})
            continue
        temporary = target.with_suffix(".partial")
        frame.to_parquet(temporary, index=False)
        temporary.replace(target)
        print(f"{number + 1}/{len(chunks)}: {frame.ticker.nunique()}/{len(chunk)} tickers", flush=True)
    return {"state": "partial" if failed else "complete", "chunks": len(chunks), "failed": failed}


def load(folder=MARKET_DIR):
    files = sorted(Path(folder).glob("bars_*.parquet"))
    if not files:
        raise FileNotFoundError("No market history yet; run: python observatory.py lab download")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
