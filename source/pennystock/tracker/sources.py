"""Social data sources. Each returns plain records; nothing here writes to disk."""
import json
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

USER_AGENT = "microcap-observatory/3.0 (research client)"
BLUESKY = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts"
APEWISDOM = "https://apewisdom.io/api/v1.0/filter/{group}/page/{page}"


class SourceError(RuntimeError):
    """A source could not be read. Callers must record this as missing data, not as silence."""


def get_json(url, params=None, attempts=4, timeout=25, opener=urlopen, sleep=time.sleep):
    if params:
        url = f"{url}?{urlencode(params)}"
    for attempt in range(attempts):
        wait = 2 ** attempt
        try:
            with opener(Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout) as response:
                return json.load(response)
        except HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                exc.close()
                raise SourceError(f"HTTP {exc.code}") from exc
            error = f"HTTP {exc.code}"
            retry_after = exc.headers.get("Retry-After", "") if exc.headers else ""
            wait = min(int(retry_after), 60) if retry_after.isdigit() else wait
            exc.close()
        except (URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            error = f"{type(exc).__name__}: {exc}"
        if attempt < attempts - 1:
            sleep(wait)
    raise SourceError(f"{error} after {attempts} attempts")


def parse_time(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def iso(value):
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _bluesky_post(raw):
    author, record = raw["author"], raw["record"]
    indexed = parse_time(raw["indexedAt"])
    try:
        created = parse_time(record["createdAt"])
    except (KeyError, ValueError):
        created = indexed
    return {
        "id": raw["uri"], "source": "bluesky", "author": author["did"],
        "author_created_at": author.get("createdAt"),
        # createdAt is set by the poster and can be wrong. Bluesky orders by the earlier of the two.
        "posted_at": iso(min(created, indexed)), "text": record.get("text", ""),
        "engagement": sum(raw.get(k, 0) for k in ("likeCount", "repostCount", "replyCount", "quoteCount")),
    }


def bluesky_posts(ticker, start, end, fetch=get_json, max_pages=40):
    """Every search result for $TICKER in [start, end), newest first.

    Cursor paging needs a login, so this walks backwards by moving `until` to the
    oldest post seen. Raises rather than returning a partial window.
    """
    posts, until = {}, end
    for number in range(1, max_pages + 1):
        page = fetch(BLUESKY, {"q": f"${ticker}", "sort": "latest", "limit": 100,
                               "since": iso(start), "until": iso(until)})
        batch = [_bluesky_post(raw) for raw in page.get("posts", [])]
        fresh = [p for p in batch if p["id"] not in posts]
        posts.update((p["id"], p) for p in batch)
        if not page.get("cursor") or not batch:
            return list(posts.values())
        oldest = min(parse_time(p["posted_at"]) for p in batch)
        # Search ignores the "$", so $CAN matches every post containing "can".
        # Give up when the pace so far cannot finish the window. A burst of posts can fill the
        # first pages, so an early exit needs a projection far past the limit.
        projected = (end - start) / max(end - oldest, timedelta(seconds=1)) * number
        if (number >= 3 and projected > max_pages * 3) or (number >= 8 and projected > max_pages * 1.25):
            raise SourceError(f"${ticker} is too common a word to search reliably")
        # Keep one millisecond of overlap for posts sharing a timestamp.
        until = min(oldest + timedelta(milliseconds=1), until - timedelta(milliseconds=1)) if fresh else until - timedelta(seconds=1)
        if until <= start:
            return list(posts.values())
    raise SourceError(f"More than {max_pages} pages for ${ticker}; use a shorter window")


def reddit_mentions(fetch=get_json, group="all-stocks"):
    """Reddit mention counts for the last 24 hours, as published by ApeWisdom. `group` is all of Reddit it reads, or one subreddit."""
    rows, page, pages = {}, 1, 1
    while page <= pages:
        data = fetch(APEWISDOM.format(group=group, page=page))
        pages = min(int(data.get("pages", 1)), 30)
        for raw in data.get("results", []):
            rows[raw["ticker"]] = {"ticker": raw["ticker"], "mentions": int(raw["mentions"] or 0),
                                   "mentions_prior": int(raw["mentions_24h_ago"] or 0),
                                   "upvotes": int(raw["upvotes"] or 0)}
        page += 1
    if not rows:
        raise SourceError("ApeWisdom returned no tickers")
    return list(rows.values())
