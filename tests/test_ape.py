import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock.tracker.ape import run_daily, snapshot, SourceError


class DailyReddit(unittest.TestCase):
    def test_page_integrity_and_missing_prior(self):
        def page(url):
            i = int(url[-1])
            return dict(current_page=i, pages=2, count=2, results=[
                dict(ticker=f"A{i}", rank=i, mentions="2", mentions_24h_ago=None)])
        self.assertIsNone(snapshot("stocks", page, lambda _: None)[1]["change"])
        with self.assertRaises(SourceError):
            snapshot("stocks", lambda url: page("1"), lambda _: None)

    def test_failed_feed_retried_without_replacing_other_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            names = p/"watch"
            names.write_text('{"stocks": {"ABC": {}}}')
            now = datetime(2026,12,25,2,tzinfo=timezone.utc)
            calls = []

            def collect(scope):
                calls.append(scope)
                if scope == "pennystocks" and calls.count(scope) == 1:
                    raise SourceError("offline")
                return [dict(ticker="ABC", mentions=2)]

            def run():
                return run_daily(p/"db", p, names, collect, lambda: now)

            self.assertEqual(run()["state"], "partial")
            self.assertEqual(run()["day"], "2026-12-24")
            self.assertEqual(run()["state"], "complete")
            self.assertEqual(len(calls), 6)
            for _ in range(20):
                now += timedelta(days=1)
                run()
            latest = p/"latest.jsonl"
            self.assertTrue(all(json.loads(x)["attention_v1"] is not None for x in latest.read_text().splitlines()))
            now += timedelta(days=2)
            run()
            self.assertTrue(all(json.loads(x)["attention_v1"] is None for x in latest.read_text().splitlines()))

    def test_a_ticker_that_was_not_listed_had_no_mentions(self):
        with tempfile.TemporaryDirectory() as temp:
            p, now = Path(temp), datetime(2026, 12, 1, 23, tzinfo=timezone.utc)
            (p/"ratings").write_text('{"stocks": {"NEW": {}}}')
            for day in range(21):
                rows = [dict(ticker="OLD", mentions=1)] + ([dict(ticker="NEW", mentions=5)] if day == 20 else [])
                report = run_daily(p/"db", p, p/"ratings", lambda scope, rows=rows: rows, lambda day=day: now + timedelta(days=day))
            latest = {r["ticker"]: r for r in map(json.loads, (p/"latest.jsonl").read_text().splitlines())}
            self.assertGreater(latest["NEW"]["attention_v1"], 2)
            self.assertLess(latest["OLD"]["attention_v1"], 1)
            self.assertEqual(report["on_page"], 5)
            self.assertEqual({json.loads(x)["ticker"] for x in (p/"on_page_30d.jsonl").read_text().splitlines()}, {"NEW"})


if __name__ == "__main__":
    unittest.main()
