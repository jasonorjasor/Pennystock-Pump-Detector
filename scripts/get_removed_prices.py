"""Daily prices of delisted companies from Alpaca. Only reads; it cannot place a trade. Safe to stop and start again.

It reads the list of companies in `runs/gone/jobs.json`. Type your own keys when asked. They are not saved.
"""
import getpass
import gzip
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BARS = "https://data.alpaca.markets/v2/stocks/bars"
HERE = Path(__file__).resolve().parents[1] / "runs" / "gone"
OUT = HERE / "prices"
GAP = .33  # Seconds between requests. The free plan allows 200 a minute.
lock, turn = threading.Lock(), [0.]


def ask(keys, **query):
    for attempt in range(6):
        with lock:
            at = turn[0] = max(time.time(), turn[0] + GAP)
        time.sleep(max(0, at - time.time()))
        request = urllib.request.Request(BARS + "?" + urllib.parse.urlencode(query), headers={"APCA-API-KEY-ID": keys[0], "APCA-API-SECRET-KEY": keys[1]})
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise PermissionError(f"Alpaca answered {error.code}") from None
            if error.code in (400, 404, 422):
                return {"bars": {}, "problem": error.code}
        except (OSError, ValueError):
            pass
        time.sleep(5 * (attempt + 1))
    raise ConnectionError("Alpaca did not answer after six tries")


def bars(keys, symbol, end, asof, adjustment):
    rows, page = [], {}
    while True:
        reply = ask(keys, symbols=symbol, timeframe="1Day", start="2022-06-01", end=end, asof=asof, feed="sip", adjustment=adjustment, limit=10000, **page)
        for part in (reply.get("bars") or {}).values():
            rows += part
        if not reply.get("next_page_token"):
            return rows
        page = {"page_token": reply["next_page_token"]}


def one(keys, job):
    path = OUT / f"{job['name']}.json.gz"
    if not path.exists():
        raw = bars(keys, job["symbol"], job["end"], job["asof"], "raw")
        # Stocks that never came near $5 are not penny stocks, so their second download is skipped.
        cheap = any(row["c"] <= 5.5 for row in raw)
        saved = job | {"raw": raw if cheap else raw[-1:], "adjusted": bars(keys, job["symbol"], job["end"], job["asof"], "split") if cheap else [], "days": len(raw)}
        temporary = path.with_suffix(".partial")
        temporary.write_bytes(gzip.compress(json.dumps(saved).encode()))
        temporary.replace(path)


def main():
    jobs = json.loads((HERE / "jobs.json").read_text(encoding="utf-8"))
    OUT.mkdir(exist_ok=True)
    keys = getpass.getpass("Paste your Alpaca paper key (hidden), then Enter: ").strip(), getpass.getpass("Paste the secret (hidden), then Enter: ").strip()
    left = [job for job in jobs if not (OUT / f"{job['name']}.json.gz").exists()]
    print(f"{len(left)} stocks to get. This takes up to {len(left) * 2 * GAP / 60 + 1:.0f} minutes. You can keep using your computer.", flush=True)
    done = 0
    with ThreadPoolExecutor(6) as pool:
        try:
            for _ in pool.map(lambda job: one(keys, job), left):
                done += 1
                if done % 50 == 0:
                    print(f"  {done} of {len(left)}", flush=True)
        except (PermissionError, ConnectionError) as error:
            pool.shutdown(cancel_futures=True)
            sys.exit(f"{error}. A wrong key gives 401 or 403. Run it again to carry on where it stopped.")
    print("Done. The keys were not saved.")


if __name__ == "__main__":
    main()
