"""Fill gaps in social coverage. Safe to stop and rerun: finished windows are not fetched again."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

from .sources import SourceError, bluesky_posts, iso, parse_time, reddit_mentions

WINDOW = timedelta(days=30)
# Search indexing lags slightly, so the newest stretch is always read again.
OVERLAP = timedelta(hours=6)
WORKERS = 4

PENNY = "pennystocks"  # r/pennystocks, as ApeWisdom names it.


def gaps(spans, start, end):
    """Parts of [start, end) that no completed window covers."""
    result, cursor = [], start
    for left, right in ((parse_time(a), parse_time(b)) for a, b in spans):
        if left > cursor:
            result.append((cursor, min(left, end)))
        cursor = max(cursor, right)
        if cursor >= end:
            break
    if cursor < end:
        result.append((cursor, end))
    return [(a, b) for a, b in result if a < b]


def plan(store, tickers, start, end, source="bluesky"):
    jobs = []
    for ticker in tickers:
        for left, right in gaps(store.covered(source, ticker), start, end):
            left = max(start, left - OVERLAP)
            while left < right:
                stop = min(left + WINDOW, right)
                jobs.append((ticker, left, stop))
                left = stop
    return jobs


def collect_bluesky(store, tickers, start, end=None, fetch_posts=bluesky_posts, workers=WORKERS):
    """Downloads run in parallel; every database write stays on this thread."""
    end = end or datetime.now(timezone.utc)
    jobs = plan(store, tickers, start, end)
    result = {"windows": len(jobs), "posts_added": 0, "failed": {}}
    with ThreadPoolExecutor(workers) as pool:
        futures = {pool.submit(fetch_posts, *job): job for job in jobs}
        for future in as_completed(futures):
            ticker, left, right = futures[future]
            stamp = iso(datetime.now(timezone.utc))
            try:
                posts = future.result()
            except (SourceError, KeyError, ValueError, TypeError) as exc:
                store.save_failure("bluesky", ticker, iso(left), iso(right), str(exc)[:300], stamp)
                result["failed"][ticker] = str(exc)[:120]
            else:
                result["posts_added"] += store.save_window("bluesky", ticker, iso(left), iso(right), posts, stamp)
    return result


def collect_reddit(store, fetch_mentions=reddit_mentions):
    """Save today's counts for all of Reddit, and for the penny stock subreddit on its own.

    A failure on the second leaves the first saved: `error` is only about the first.
    """
    stamp, found = iso(datetime.now(timezone.utc)), {"tickers": 0, "error": None, PENNY: 0}
    try:
        rows = fetch_mentions()
        store.save_reddit(rows, stamp)
        found["tickers"] = len(rows)
    except (SourceError, KeyError, ValueError, TypeError) as exc:
        return found | {"error": str(exc)[:200]}
    try:
        rows = fetch_mentions(group=PENNY)
        store.save_subreddit(PENNY, rows, stamp)
        found[PENNY] = len(rows)
    except (SourceError, KeyError, ValueError, TypeError) as exc:
        found[PENNY] = f"failed ({str(exc)[:200]})"
    return found
