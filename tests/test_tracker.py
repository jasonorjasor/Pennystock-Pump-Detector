"""Social tracker tests. No network: sources are driven by fake responses."""
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock.calendar import logged_late, outcome_sessions, sessions_between
from pennystock.core import outcome_from_bars
from pennystock.storage import save_csv, save_json
from pennystock.tracker import evaluate, halts, signals, site
from pennystock.tracker.collect import collect_bluesky, collect_reddit, gaps
from pennystock.tracker.sources import SourceError, bluesky_posts, get_json, iso, parse_time, reddit_mentions
from pennystock.tracker.store import open_store
from pennystock.tracker.text import cashtags, shingles, similarity, skeleton

UTC = timezone.utc


def when(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def raw(number, posted, text="$ABCD moving", author="did:plc:one", indexed=None):
    return {"uri": f"at://{author}/app.bsky.feed.post/{number}", "indexedAt": iso(indexed or posted),
            "author": {"did": author, "handle": "someone.example", "createdAt": "2025-01-01T00:00:00Z"},
            "record": {"createdAt": iso(posted), "text": text}, "likeCount": 2, "repostCount": 1}


def post(number, posted, text="$ABCD moving", author="one"):
    return {"id": f"p{number}", "author": author, "author_created_at": None, "posted_at": iso(posted),
            "text": text, "engagement": 0}


class FakeSearch:
    """Behaves like the live endpoint: newest first, 100 per page, cursor present when more remain."""
    def __init__(self, posts):
        self.posts, self.calls = sorted(posts, key=lambda p: p["indexedAt"], reverse=True), 0

    def __call__(self, url, params):
        self.calls += 1
        hits = [p for p in self.posts if params["since"] <= p["indexedAt"] < params["until"]]
        return {"posts": hits[:100]} | ({"cursor": "more"} if len(hits) > 100 else {})


class TextTests(unittest.TestCase):
    def test_cashtags_ignore_prices_words_and_lowercase(self):
        self.assertEqual(cashtags("$FEMY up, ($TDIC) $BRK.B $5.20 US$AB $can $TOOLONG x$ABC"), ["BRK.B", "FEMY", "TDIC"])

    def test_same_template_matches_and_different_text_does_not(self):
        a = skeleton("Trading Halted for $JYD at 11:53:26 on NASDAQ https://x.co/1")
        b = skeleton("Trading Halted for $PRPL at 09:47:40 on NASDAQ https://x.co/2")
        self.assertEqual(a, b)
        other = skeleton("I think the offering will crush holders of $JYD next week")
        self.assertLess(similarity(shingles(a), shingles(other)), 0.1)


class SourceTests(unittest.TestCase):
    start, end = when("2026-10-01"), when("2026-10-31")

    def test_walks_back_through_every_page_without_duplicates(self):
        posts = [raw(i, self.end - timedelta(hours=2 * i + 1)) for i in range(350)]
        fake = FakeSearch(posts)
        found = bluesky_posts("ABCD", self.start, self.end, fetch=fake)
        self.assertEqual(len(found), 350)
        self.assertEqual(len({p["id"] for p in found}), 350)
        self.assertEqual(fake.calls, 4)

    def test_common_word_fails_instead_of_returning_a_partial_window(self):
        fake = FakeSearch([raw(i, self.end - timedelta(minutes=i + 1)) for i in range(5000)])
        with self.assertRaisesRegex(SourceError, "too common"):
            bluesky_posts("CAN", self.start, self.end, fetch=fake)
        self.assertLessEqual(fake.calls, 3)

    def test_a_burst_at_the_end_of_a_window_is_not_mistaken_for_a_common_word(self):
        burst = [raw(i, self.end - timedelta(minutes=9 * i + 1)) for i in range(500)]
        quiet = [raw(f"q{i}", self.start + timedelta(hours=i)) for i in range(50)]
        self.assertEqual(len(bluesky_posts("ABCD", self.start, self.end, fetch=FakeSearch(burst + quiet))), 550)

    def test_backdated_and_future_post_times_use_the_earlier_clock(self):
        indexed = when("2026-10-10")
        fake = FakeSearch([raw(1, when("2027-01-01"), indexed=indexed)])
        self.assertEqual(parse_time(bluesky_posts("ABCD", self.start, self.end, fetch=fake)[0]["posted_at"]), indexed)

    def test_retries_server_errors_but_not_refusals(self):
        def opener(codes):
            def call(request, timeout):
                code = codes.pop(0)
                if code != 200:
                    raise HTTPError(request.full_url, code, "", {}, io.BytesIO())
                return io.BytesIO(b'{"ok": true}')
            return call
        waits = []
        self.assertEqual(get_json("https://example.test", opener=opener([503, 429, 200]), sleep=waits.append), {"ok": True})
        self.assertEqual(len(waits), 2)
        with self.assertRaisesRegex(SourceError, "403"):
            get_json("https://example.test", opener=opener([403]), sleep=waits.append)
        self.assertEqual(len(waits), 2)

    def test_reddit_reads_all_pages_and_rejects_an_empty_response(self):
        def fetch(url):
            page = int(url.rsplit("/", 1)[1])
            return {"pages": 2, "results": [{"ticker": f"T{page}", "mentions": "3", "mentions_24h_ago": None, "upvotes": 4}]}
        self.assertEqual([r["ticker"] for r in reddit_mentions(fetch)], ["T1", "T2"])
        with self.assertRaises(SourceError):
            reddit_mentions(lambda url: {"pages": 1, "results": []})


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "t.db"
        context = open_store(self.db)
        self.store = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)


class CollectTests(StoreCase):
    start, end = when("2026-09-01"), when("2026-10-15")

    def test_gaps(self):
        day = lambda n: when(f"2026-09-{n:02d}")
        self.assertEqual(gaps([(iso(day(3)), iso(day(5))), (iso(day(8)), iso(day(9)))], day(1), day(10)),
                         [(day(1), day(3)), (day(5), day(8)), (day(9), day(10))])
        self.assertEqual(gaps([(iso(day(1)), iso(day(20)))], day(2), day(10)), [])

    def test_rerun_adds_nothing_and_failure_is_retried(self):
        broken = {"on": True}
        def fetch(ticker, start, end):
            if ticker == "WXYZ" and broken["on"]:
                raise SourceError("HTTP 500")
            return [post(f"{ticker}{start:%m%d}", start + timedelta(hours=1), f"${ticker} news")]
        first = collect_bluesky(self.store, ["ABCD", "WXYZ"], self.start, self.end, fetch)
        self.assertEqual((first["windows"], first["posts_added"], list(first["failed"])), (4, 2, ["WXYZ"]))
        self.assertEqual(self.store.covered("bluesky", "WXYZ"), [])
        broken["on"] = False
        second = collect_bluesky(self.store, ["ABCD", "WXYZ"], self.start, self.end, fetch)
        self.assertEqual((second["windows"], second["posts_added"], second["failed"]), (2, 2, {}))
        self.assertEqual(collect_bluesky(self.store, ["ABCD", "WXYZ"], self.start, self.end, fetch)["windows"], 0)

    def test_only_literal_cashtags_are_kept_and_authors_are_hashed(self):
        found = FakeSearch([raw(1, self.start, "$ABCD", "did:plc:secret"), raw(2, self.start, "abcd the word", "did:plc:secret")])
        rows = bluesky_posts("ABCD", self.start, self.end, fetch=found)
        self.assertEqual(len(rows), 2)
        self.assertEqual(self.store.save_window("bluesky", "ABCD", iso(self.start), iso(self.end), rows, iso(self.end)), 1)
        self.assertNotIn(b"plc:secret", self.db.read_bytes())
        self.assertNotIn(b"someone.example", self.db.read_bytes())

    def test_reddit_failure_is_reported_not_raised(self):
        def fail():
            raise SourceError("HTTP 503")
        self.assertEqual(collect_reddit(self.store, fail)["error"], "HTTP 503")

    def test_penny_stock_subreddit_is_saved_apart_and_cannot_lose_the_rest(self):
        row = {"ticker": "ABCD", "mentions": 3, "mentions_prior": 1, "upvotes": 4}
        def fetch(group="all-stocks"):
            return [row, row | {"ticker": "EFGH"}] if group == "all-stocks" else [row]
        def half(group="all-stocks"):
            if group != "all-stocks":
                raise SourceError("HTTP 503")
            return [row]
        self.assertEqual(collect_reddit(self.store, fetch), {"tickers": 2, "error": None, "pennystocks": 1})
        self.assertEqual(self.store.rows("SELECT name, ticker, mentions FROM subreddit"), [{"name": "pennystocks", "ticker": "ABCD", "mentions": 3}])
        found = collect_reddit(self.store, half)
        self.assertEqual((found["tickers"], found["error"], found["pennystocks"]), (1, None, "failed (HTTP 503)"))


HALT = """<rss xmlns:ndaq="http://www.nasdaqtrader.com/"><channel><item><ndaq:HaltDate>{day}</ndaq:HaltDate>
<ndaq:HaltTime>09:41:07   .123</ndaq:HaltTime><ndaq:IssueSymbol>{ticker}</ndaq:IssueSymbol><ndaq:Mkt>Q</ndaq:Mkt>
<ndaq:ReasonCode>{reason}</ndaq:ReasonCode><ndaq:ResumptionDate/><ndaq:ResumptionTradeTime/></item></channel></rss>"""


class HaltTests(StoreCase):
    DAYS = tuple(sessions_between("2026-10-19", "2026-10-22"))

    def collect(self, fetch, limit=None):
        waits = []
        return halts.collect_halts(self.store, self.DAYS, limit, fetch, waits.append), waits

    def test_feed_is_read_and_a_blank_resumption_is_kept_as_unknown(self):
        row = halts.parse(HALT.format(day="10/21/2026", ticker="ABCD", reason="LUDP"))[0]
        self.assertEqual((row["ticker"], row["day"], row["time"], row["resumed_day"]), ("ABCD", "2026-10-21", "09:41:07", None))
        with self.assertRaises(SourceError):
            halts.parse("<html>blocked")

    def test_requests_are_a_minute_apart_newest_first_and_never_repeated(self):
        seen = []
        def fetch(day):
            seen.append(str(day.date()))
            if seen.count("2026-10-21") == 1 and seen[-1] == "2026-10-21":
                raise SourceError("timed out")
            return []
        first, waits = self.collect(fetch, limit=3)
        self.assertEqual((seen, first["days_added"], first["days_left"]), (["2026-10-22", "2026-10-21", "2026-10-20"], 2, 2))
        self.assertEqual(waits, [halts.SPACING] * 2)
        self.assertGreaterEqual(halts.SPACING, 60)
        second, _ = self.collect(fetch)
        self.assertEqual((seen[3:], second["days_left"]), (["2026-10-21", "2026-10-19"], 0))

    def test_evidence_counts_only_collected_sessions_and_volatility_codes(self):
        reasons = {"2026-10-22": ("AAA", "LUDP"), "2026-10-21": ("BBB", "T3")}
        def fetch(day):
            ticker, reason = reasons.get(str(day.date()), ("ZZZ", "D"))
            return halts.parse(HALT.format(day=f"{day:%m/%d/%Y}", ticker=ticker, reason=reason))
        self.collect(fetch, limit=2)
        panel = pd.DataFrame([(d, t, t == "AAA", True, t == "AAA") for d in self.DAYS for t in ("AAA", "BBB")],
                             columns=["session", "ticker", "alert", "known", "reversal"])
        found = halts.evidence(self.store, panel)
        self.assertEqual((found["sessions"], found["alert_days"], found["alert_paused"], found["ordinary_paused"]), (2, 2, .5, 0))
        self.assertEqual((found["finished_paused"], found["reversal_paused"]), (1, 1))


class SignalTests(StoreCase):
    def test_posts_after_the_close_count_toward_the_next_session(self):
        closes = signals.session_closes("2026-11-23", "2026-12-01")
        times = pd.to_datetime(["2026-11-25T20:59Z", "2026-11-25T21:01Z", "2026-11-27T17:59Z", "2026-11-27T18:01Z"], utc=True)
        # Thanksgiving is closed and the next day closes at 1 p.m. Eastern.
        self.assertEqual([str(s.date()) for s in signals.assign_sessions(times, closes)],
                         ["2026-11-25", "2026-11-27", "2026-11-27", "2026-11-30"])

    def test_surprise_is_ordered_and_honest_about_its_own_rate(self):
        quiet, busy = [0] * 20, [5] * 20
        self.assertEqual(signals.surprise(0, quiet), 0)
        self.assertLess(signals.surprise(1, quiet), 2)
        self.assertGreater(signals.surprise(3, quiet), signals.surprise(2, quiet))
        self.assertLess(signals.surprise(5, busy), 1)
        rng = np.random.default_rng(0)
        draws = rng.poisson(1.0, (3000, 21))
        share = np.mean([signals.surprise(row[-1], row[:-1]) >= 1 for row in draws])
        self.assertLessEqual(share, 0.12)

    def test_uncollected_sessions_are_missing_not_zero(self):
        stamp = "2026-12-01T00:00:00.000000Z"
        self.store.save_window("bluesky", "ABCD", "2026-10-01T00:00:00.000000Z", "2026-11-14T00:00:00.000000Z",
                               [post(1, when("2026-11-12T15:00"))], stamp)
        self.store.save_failure("bluesky", "ABCD", "2026-11-14T00:00:00.000000Z", stamp, "HTTP 500", stamp)
        frame = signals.daily_attention(self.store, "2026-10-08", "2026-11-20").set_index("session")
        self.assertEqual(frame.authors[pd.Timestamp("2026-11-12")], 1)
        self.assertEqual(frame.authors[pd.Timestamp("2026-11-11")], 0)
        self.assertTrue(np.isnan(frame.authors[pd.Timestamp("2026-11-18")]))
        self.assertGreater(frame.surprise[pd.Timestamp("2026-11-12")], 1)

    def test_automation_and_copy_paste_are_different_things(self):
        base = when("2026-11-02T15:00")
        rows = [post(i, base + timedelta(days=i), f"Trading Halted for $ABCD at 11:{i}0 on NASDAQ volatility pause", "bot") for i in range(6)]
        rows += [post(f"h{i}", base + timedelta(days=i), text, "human") for i, text in enumerate(
            ["$ABCD offering looks bad", "why is $ABCD red today", "sold my $ABCD at a loss", "$ABCD earnings next week maybe", "$ABCD chart is ugly"])]
        promo = "$ABCD is about to explode join the group before Monday open"
        rows += [post("c1", base, promo, "x"), post("c2", base + timedelta(hours=5), promo + "!!", "y"),
                 post("c3", base + timedelta(days=9), promo, "z")]
        self.store.save_window("bluesky", "ABCD", iso(base - timedelta(days=1)), iso(base + timedelta(days=30)), rows, iso(base))
        posts = signals.load_posts(self.store)
        bot = posts[posts.text.str.contains("Halted")].author.iloc[0]
        self.assertEqual(signals.automated_authors(posts), {bot})
        groups = signals.copy_paste_groups(posts)
        copied = set(posts[posts.text.str.contains("explode") & posts.posted_at.lt(pd.Timestamp(base) + pd.Timedelta(days=1))].id)
        self.assertEqual([(g["accounts"], set(g["ids"])) for g in groups], [(2, copied)])


class EvaluateTests(unittest.TestCase):
    def test_base_rate_matches_hand_count(self):
        rows = [{"ticker": t, "session": s, "alert": a, "reversal": r, "return_10d": -0.1}
                for t, s, a, r in [("A", 1, True, True), ("A", 2, False, False), ("B", 1, True, True),
                                   ("B", 2, True, False), ("B", 3, False, True), ("B", 4, False, False)]]
        result = evaluate.base_rate(pd.DataFrame(rows))
        self.assertAlmostEqual(result["alert_rate"], 2 / 3)
        self.assertAlmostEqual(result["ordinary_rate"], 1 / 3)
        self.assertLessEqual(result["ci"][0], result["difference"])
        self.assertIsNone(evaluate.base_rate(pd.DataFrame(rows[:1])))

    def test_fast_outcomes_equal_the_frozen_rule(self):
        rng, windows = np.random.default_rng(3), {}
        sessions = sessions_between("2026-06-01", "2026-08-31")
        bars, days = {}, []
        for ticker in ("A", "B", "C"):
            close = 3 * np.exp(np.cumsum(rng.normal(0, .06, len(sessions))))
            frame = pd.DataFrame({"Open": close, "High": close * 1.02, "Low": close * .98, "Close": close, "Volume": 1000.0}, index=sessions)
            frame.iloc[rng.integers(0, len(sessions)), 4] = 0
            bars[ticker] = frame.drop(sessions[rng.integers(0, len(sessions))])
            days += [{"ticker": ticker, "session": str(s.date()), "alert": bool(rng.integers(2))} for s in sessions]
        fast = evaluate.day_outcomes(pd.DataFrame(days), bars).set_index(["ticker", "session"])
        slow = {}
        for d in days:
            window = windows.get(d["session"])
            if window is None:
                window = windows[d["session"]] = outcome_sessions(d["session"])
            result = outcome_from_bars(bars[d["ticker"]], d["session"], window, sessions[-1])
            if result["state"] == "final":
                slow[d["ticker"], d["session"]] = result
        self.assertEqual(set(fast.index), set(slow))
        self.assertGreater(len(slow), 60)
        self.assertEqual({k: bool(v) for k, v in fast.reversal.items()}, {k: r["outcome"] == "sharp_reversal" for k, r in slow.items()})
        self.assertEqual(len(set(fast.reversal)), 2)

    def test_an_alert_logged_after_the_next_open_is_counted_as_late(self):
        days = pd.DataFrame({"session": ["2026-11-25", "2026-11-25"], "alert": True,
                             "observed_at": ["2026-11-27T14:00:00+00:00", "2026-11-27T15:00:00+00:00"]})
        days["late"] = logged_late(days.session, days.observed_at)
        record = evaluate.record_quality(days, "2026-11-25", "2026-11-27")
        self.assertEqual(record, {"expected": 2, "on_time": 1, "missed": 1, "missed_fridays": 1, "recovered": 0, "alerts": 1, "late_alerts": 1})

    def test_the_archive_with_a_usable_last_price_wins(self):
        dates = sessions_between("2026-10-01", "2026-10-09")
        good = pd.DataFrame({"Date": dates, "Open": 2.0, "High": 2.0, "Low": 2.0, "Close": 2.0, "Volume": 100})
        blank = good.copy()
        blank.loc[len(blank) - 1, "Close"] = np.nan
        with tempfile.TemporaryDirectory() as root:
            for name, bars in (("2026-10-08_z", good.iloc[:-1]), ("2026-10-09_a", good.iloc[2:]), ("2026-10-09_catchup_b", blank)):
                save_csv(Path(root) / "attempts" / name / "bars/ABCD.csv", bars)
            chosen = evaluate.archived_bars(root)["ABCD"]
        self.assertEqual((len(chosen), chosen.Close.iloc[-1]), (7, 2.0))

    def test_a_finished_outcome_survives_newer_files_with_gaps(self):
        dates = sessions_between("2026-08-03", "2026-10-09")
        close = 3 * np.exp(np.cumsum(np.random.default_rng(5).normal(0, .06, len(dates))))
        full = pd.DataFrame({"Date": dates, "Open": close, "High": close * 1.02, "Low": close * .98, "Close": close, "Volume": 1000.0})
        # The newer file starts later, lacks two sessions, and was downloaded after a 1-for-4 reverse split.
        newer = full.iloc[8:].drop(index=[20, 33]).assign(Volume=250.0)
        newer[["Open", "High", "Low", "Close"]] *= 4
        blank = full.iloc[[-1]].assign(Close=np.nan)
        days = pd.DataFrame({"ticker": "ABCD", "session": [str(d.date()) for d in dates], "alert": True})
        with tempfile.TemporaryDirectory() as root:
            save_csv(Path(root) / "attempts/2026-10-08_a/bars/ABCD.csv", full.iloc[:-1])
            before = evaluate.day_outcomes(days, evaluate.archived_bars(root))
            save_csv(Path(root) / "attempts/2026-10-09_b/bars/ABCD.csv", newer)
            save_csv(Path(root) / "attempts/2026-10-12_c/bars/ABCD.csv", blank)
            bars = evaluate.archived_bars(root)["ABCD"]
            after = evaluate.day_outcomes(days, {"ABCD": bars})
        self.assertEqual(len(before), len(dates) - 11)
        pd.testing.assert_frame_equal(after.iloc[:-1], before)
        self.assertEqual(len(after), len(dates) - 10)
        np.testing.assert_allclose(bars.Close, close * 4)
        np.testing.assert_allclose(bars.Volume, 250)

    def attention(self, pattern):
        sessions = sessions_between("2026-06-01", "2026-10-30")
        frames = []
        for n in range(8):
            values = np.ones(len(sessions))
            for offset, value in pattern.items():
                values[60 + offset] = value
            frames.append(pd.DataFrame({"session": sessions, "ticker": f"T{n}", "authors": values}))
        return pd.concat(frames), [(f"T{n}", str(sessions[60].date())) for n in range(8)]

    def test_event_study_separates_leading_from_following(self):
        study = evaluate.event_study(*self.attention({-2: 6, -1: 6}))
        self.assertGreater(study["phases"]["before"]["ci"][0], 0)
        self.assertEqual(study["phases"]["alert_day"]["lift"], 0)
        self.assertEqual(site.attention_headline(study), "People start talking before the alert")
        study = evaluate.event_study(*self.attention({0: 5, 1: 3}))
        self.assertEqual(study["phases"]["before"]["lift"], 0)
        self.assertEqual(study["phases"]["alert_day"]["lift"], 4)
        self.assertEqual(site.attention_headline(study), "The talk starts when the price moves, not before")

    def test_event_study_drops_events_with_missing_coverage(self):
        attention, events = self.attention({0: 5})
        hole = attention.ticker.eq("T0") & attention.session.eq(pd.Timestamp(events[0][1]) - pd.Timedelta(days=1))
        if not hole.any():
            hole = attention.ticker.eq("T0")
        attention.loc[hole, "authors"] = np.nan
        self.assertEqual(evaluate.event_study(attention, events)["events"], 7)


class SiteTests(StoreCase):
    def test_page_is_built_from_a_workspace_without_leaking_posts(self):
        workspace = Path(self.temp.name) / "study"
        sessions = sessions_between("2026-06-01", "2026-10-30")
        price = np.full(len(sessions), 2.0) + np.arange(len(sessions)) % 2 * .02
        volume = np.full(len(sessions), 1000.0) + np.arange(len(sessions)) % 3
        spike = 80
        price[spike], volume[spike] = 3.0, 90000
        price[spike + 1:] = 1.5
        bars = pd.DataFrame({"Date": sessions, "Open": price, "High": price * 1.01, "Low": price * .99, "Close": price, "Volume": volume})
        save_csv(workspace / "attempts/2026-10-30_a/bars/ABCD.csv", bars)
        days = sessions[70:]
        save_csv(workspace / "observations.csv", pd.DataFrame({
            "ticker": "ABCD", "session": [str(s.date()) for s in days],
            "scan_status": ["alert" if s == sessions[spike] else "no_signal" for s in days],
            "observed_at": [f"{s.date()}T22:00:00+00:00" for s in days]}).drop(index=5))
        save_json(workspace / "study.json", {"started_session": str(days[0].date())})
        before = {p: p.read_bytes() for p in workspace.rglob("*") if p.is_file()}
        self.store.save_window("bluesky", "ABCD", iso(when("2026-05-01")), iso(when("2026-11-05")),
                               [post(1, sessions[spike].to_pydatetime().replace(hour=15, tzinfo=UTC), "$ABCD </script> private words")], iso(when("2026-11-05")))
        out = Path(self.temp.name) / "out/index.html"
        result = site.build_site(workspace, self.db, out)
        page = out.read_text(encoding="utf-8")
        self.assertEqual(result["through"], "2026-10-30")
        self.assertNotIn("private words", page)
        self.assertNotIn(signals.load_posts(self.store).author[0], page)
        data = json.loads(page.split('id="data">')[1].split("</script>")[0])
        self.assertEqual((data["record"]["alerts"], data["rates"]["alert_rate"], data["events"]["events"]), (1, 1.0, 1))
        self.assertEqual((data["record"]["missed"], data["record"]["late_alerts"]), (1, 0))
        self.assertEqual(before, {p: p.read_bytes() for p in workspace.rglob("*") if p.is_file()})


if __name__ == "__main__":
    unittest.main()
