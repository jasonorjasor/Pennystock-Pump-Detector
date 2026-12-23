"""Attention scores from sparse daily counts, plus automation and copy-paste checks."""
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy.stats import nbinom

from ..calendar import calendar
from .text import shingles, similarity, skeleton

BASELINE_SESSIONS = 20
# Prior worth five sessions at 0.2 authors each, so one lone post after a silent month
# scores 1.4 (about one day in 26) rather than looking extreme.
PRIOR_RATE, PRIOR_SESSIONS = 0.2, 5.0
TEMPLATE_SIMILARITY = 0.7
TEMPLATE_MIN_POSTS = 5
COPY_WINDOW = pd.Timedelta(hours=72)
COPY_MIN_WORDS = 6


def session_closes(start, end):
    """Market close (UTC) for each NYSE session, indexed by session date."""
    return calendar().schedule(start_date=start, end_date=end).market_close


def assign_sessions(times, closes):
    """The session a post could first have informed: after the close counts toward the next one."""
    position = pd.DatetimeIndex(closes).searchsorted(pd.DatetimeIndex(times), side="left")
    sessions = np.append(closes.index.to_numpy(), np.datetime64("NaT"))
    return pd.DatetimeIndex(sessions[position])


def surprise(count, baseline):
    """-log10 P(at least `count` authors today | the baseline sessions).

    Authors per session are Poisson with a Gamma prior on the rate, so tomorrow's count
    is negative binomial. 1.0 is a one-in-ten day, 2.0 is one in a hundred. A z-score is
    unusable here because most baselines are nearly all zeros.
    """
    shape = PRIOR_RATE * PRIOR_SESSIONS + float(np.sum(baseline))
    sessions = PRIOR_SESSIONS + len(baseline)
    tail = nbinom.sf(count - 1, shape, sessions / (sessions + 1))
    return float(-np.log10(max(tail, 1e-12)))


def automated_authors(posts):
    """Authors who mostly repeat one template with the numbers and tickers swapped.

    A behavioural label. Most of these are openly run news and scanner feeds.
    """
    flagged = set()
    for author, texts in posts.drop_duplicates("id").groupby("author").text:
        if len(texts) < TEMPLATE_MIN_POSTS:
            continue
        sets = [shingles(skeleton(t)) for t in texts.tail(60)]
        repeats = sum(any(similarity(a, b) >= TEMPLATE_SIMILARITY for j, b in enumerate(sets) if j != i)
                      for i, a in enumerate(sets))
        if repeats / len(sets) >= 0.5:
            flagged.add(author)
    return flagged


def _root(parent, i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def copy_paste_groups(posts):
    """Near-identical posts about one ticker by different accounts within 72 hours."""
    groups = []
    for ticker, frame in posts.sort_values("posted_at").groupby("ticker"):
        rows = [(r.id, r.author, r.posted_at, shingles(skeleton(r.text))) for r in frame.itertuples()
                if len(skeleton(r.text).split()) >= COPY_MIN_WORDS]
        parent = list(range(len(rows)))
        for i, (_, author, when, words) in enumerate(rows):
            for j in range(i + 1, len(rows)):
                if rows[j][2] - when > COPY_WINDOW:
                    break
                if rows[j][1] != author and similarity(words, rows[j][3]) >= TEMPLATE_SIMILARITY:
                    parent[_root(parent, j)] = _root(parent, i)
        members = defaultdict(list)
        for i, row in enumerate(rows):
            members[_root(parent, i)].append(row)
        for group in members.values():
            if len({r[1] for r in group}) >= 2:
                groups.append({"ticker": ticker, "posts": len(group), "accounts": len({r[1] for r in group}),
                               "start": group[0][2], "end": group[-1][2], "ids": [r[0] for r in group]})
    return groups


def load_posts(store):
    frame = pd.DataFrame(store.rows(
        "SELECT m.ticker, p.id, p.author, p.author_created_at, p.posted_at, p.text, p.engagement, p.n_cashtags "
        "FROM mentions m JOIN posts p ON p.id = m.post_id ORDER BY p.posted_at"),
        columns=["ticker", "id", "author", "author_created_at", "posted_at", "text", "engagement", "n_cashtags"])
    frame["posted_at"] = pd.to_datetime(frame.posted_at, utc=True, format="ISO8601")
    return frame


def daily_attention(store, sessions_from, sessions_to, exclude=frozenset()):
    """Distinct authors per ticker and session, only where collection was complete.

    `authors` is NaN for a session that was not fully collected, so a gap is never read
    as a quiet day. `surprise` needs 20 collected sessions before it is computed.
    """
    closes = session_closes(pd.Timestamp(sessions_from) - pd.Timedelta(days=7), sessions_to)
    posts = load_posts(store)
    if exclude:
        posts = posts[~posts.author.isin(exclude)]
    posts = posts.assign(session=assign_sessions(posts.posted_at, closes) if len(posts) else pd.NaT)
    counts = posts.groupby(["ticker", "session"]).agg(authors=("author", "nunique"), posts=("id", "nunique"))
    close = closes.dt.tz_convert("UTC")
    opened = close.shift(1)
    frames = []
    for (ticker,) in store.db.execute("SELECT DISTINCT ticker FROM coverage WHERE source='bluesky' ORDER BY ticker").fetchall():
        frame = pd.DataFrame(index=closes.index[1:])
        spans = [(pd.Timestamp(a), pd.Timestamp(b)) for a, b in store.covered("bluesky", ticker)]
        complete = np.array([any(a <= opened[s] and b >= close[s] for a, b in spans) for s in frame.index], dtype=bool)
        own = counts.loc[ticker] if ticker in counts.index.get_level_values(0) else counts.iloc[:0].droplevel(0)
        for column in ("authors", "posts"):
            frame[column] = own[column].reindex(frame.index).fillna(0).where(complete)
        values = frame.authors.to_numpy()
        frame["surprise"] = [
            surprise(values[i], values[i - BASELINE_SESSIONS:i])
            if i >= BASELINE_SESSIONS and not np.isnan(values[i - BASELINE_SESSIONS:i + 1]).any() else np.nan
            for i in range(len(values))]
        frame["ticker"] = ticker
        frames.append(frame.rename_axis("session").reset_index())
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
        columns=["session", "authors", "posts", "surprise", "ticker"])
