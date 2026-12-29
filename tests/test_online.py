"""Nothing with a price in it may be published, and nothing at all until it is switched on."""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock import background, check, cli, online, page, reports, shareable, tracker
from pennystock.lab import higher, sudden


SAID = "AA costs more than $20. This check was not tested on stocks like that, so it gives no rating."


def stock(text="Jumped 50% in one day", message=SAID, sign=None, **more):
    fell = check.reference()["signs"]["jump"][0]["fell"]
    return {"company": "AA Company", "state": "not_covered", "message": message, "signs": [{"text": text, "fell": fell, "usual": fell} | (sign or {})]} | more


class OnlineTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(held.cleanup)
        self.root = Path(held.name)
        (self.root / "site").mkdir()
        (self.root / "site" / "index.html").write_text("page")
        (self.root / "ratings").mkdir()
        self.places = {"ratings": self.root / "ratings", "site": self.root / "site"}
        listed = {"identities": [{"symbol": "AA", "venue": "A", "issuer": "AA Company"}, {"symbol": "GONE", "venue": "N", "issuer": "Gone Inc."}]}
        registry = patch.object(online, "read_registry", return_value=listed)
        registry.start()
        self.addCleanup(registry.stop)
        self.write("Costs 50 cents a share or less ($0.43)")
        (self.root / "ratings" / "prices.json").write_text('{"closes": "secret"}')
        (self.root / "ratings" / "trades.json").write_text('{"trades": "secret"}')

    def write(self, text="Jumped 50% in one day", top=None, **more):
        ratings = {"session": "2026-12-24", "rated": 1, "stocks": {"AA": stock(text, **more)}} | (top or {})
        (self.root / "ratings" / "ratings.json").write_text(json.dumps(ratings))

    def test_prices_stay_behind(self):
        made = online.export(self.root / "out", **self.places)
        self.assertEqual(made, {"session": "2026-12-24", "rated": 1})
        saved = json.loads((self.root / "out/data/ratings.json").read_text())
        self.assertEqual(saved["stocks"]["AA"]["signs"][0]["text"], "Costs 50 cents a share or less")
        self.assertTrue(saved["online"])
        self.assertEqual(saved["exchanges"], {"AA": "AMEX"})
        self.assertFalse((self.root / "out/data/prices.json").exists())
        everything = "".join(p.read_text(encoding="utf-8") for p in (self.root / "out").rglob("*") if p.is_file())
        self.assertNotIn("secret", everything)
        self.assertIn("MADEA", everything)

    def test_a_price_in_any_disguise_stops_everything(self):
        said = [f"AA closed at {price}." for price in ("$0.43", "$5.10", "$5", "0.43 dollars", "43 cents", "0.4312")]
        cases = [{"message": words} for words in said] + [{"message": f"{SAID} {words}"} for words in said]
        cases += [{"text": words} for words in (*said, "Costs 50 cents a share or less ($0.43) today", "Costs 50 cents a share or less (0.43)", "Jumped 50% in one day, to 0.43")]
        cases += [{"sign": extra} for extra in ({"note": "It closed at $0.43."}, {"against": "0.43"}, {"fell": .4312}, {"usual": .43}, {"close": .4312})]
        cases += [{"close": .4312}, {"fell": .4312}, {"higher": 1.07}, {"cik": .43}, {"missing": ["0.43"]}, {"session": "0.43"}, {"level": "$0.43"}, {"year": .43}]
        cases += [{"top": extra} for extra in ({"closes": {"AA": [.41, .43]}}, {"usual": .4312}, {"riskiest": ["0.43"]}, {"reasons": {"price": "0.43"}}, {"doubling": {"path": [.43]}},
                                               {"halts": {"checked": "2026-12-24T23:57+00:00", "stopped": {"AA": {"since": "2026-12-18", "why": "it fell to 0.43"}}}})]
        for case in cases:
            self.write(**case)
            with self.subTest(case), self.assertRaises(ValueError) as stopped:
                online.export(self.root / "never", **self.places)
            self.assertNotIn("0.43", str(stopped.exception))
        self.assertFalse((self.root / "never").exists())

    def test_each_price_range_may_quote_its_own_counts_only(self):
        cheap, dear = (r["signs"]["jump"][0]["fell"] for r in (check.reference(), check.reference(higher.REFERENCE)))
        self.assertNotEqual(cheap, dear)
        for fell, more, fits in ((dear, {"dear": True, "caution": check.CAUTION}, True), (cheap, {"dear": True}, False), (dear, {}, False), (dear, {"dear": True, "caution": "It is $6.40"}, False)):
            self.write(sign={"fell": fell, "usual": fell}, **more)
            with self.subTest(more, fits=fits):
                if fits:
                    online.export(self.root / "both", **self.places)
                else:
                    with self.assertRaises(ValueError):
                        online.export(self.root / "never", **self.places)

    def test_a_suddenly_busy_stock_quotes_only_counts_from_such_days(self):
        busy, cheap = check.reference(sudden.REFERENCE), check.reference()["signs"]["jump"][0]["fell"]
        low, dear = (busy[kind]["signs"]["jump"][0]["fell"] for kind in ("low", "dear"))
        for fell, more, fits in ((low, {"sudden": True, "jumped": True}, True), (dear, {"sudden": True, "dear": True}, True),
                                 (dear, {"sudden": True}, False), (cheap, {"sudden": True}, False), (low, {}, False)):
            self.write(sign={"fell": fell, "usual": fell}, **more)
            with self.subTest(more, fell=fell):
                if fits:
                    online.export(self.root / "busy", **self.places)
                    shutil.rmtree(self.root / "busy")
                else:
                    with self.assertRaises(ValueError):
                        online.export(self.root / "never", **self.places)

    def test_company_names_come_from_the_exchanges(self):
        self.write(company="AA Company $0.43", top={"others": {"GONE": ["0.43 Inc.", "gone"]}})
        online.export(self.root / "out", **self.places)
        saved = json.loads((self.root / "out/data/ratings.json").read_text())
        self.assertEqual((saved["stocks"]["AA"]["company"], saved["others"]), ("AA Company", {"GONE": ["Gone Inc.", "gone"]}))

    def test_a_stray_file_beside_the_page_is_not_published(self):
        (self.root / "site" / "prices.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "prices.json is not part of the page"):
            online.export(self.root / "never", **self.places)

    def test_every_sentence_the_check_can_write_is_allowed(self):
        """Or a new wording would stop the daily update."""
        month, said = pd.Timestamp("2026-06-30"), []
        for name, (_, edges, words) in check.SIGNS.items():
            values = [-.5, -.004] if name == "price" else [*edges, .999, 1] if name == "crash" else [*edges, 1, 12.5, 1234.5]
            said += [words(v) for v in values if v <= {"crash": 1, "swings": 12.5}.get(name, v)]
        said += [words.format("December 5") for words in check.FILED.values()]
        for lost in (.9, .985, .999):
            row = SimpleNamespace(lost_90=True, new=True, doubled_before=True, year=1 - lost, listed=month, doubled_on=month, since=-lost)
            said += background._words(row).values()
        said += background._words(SimpleNamespace(lost_90=False, new=False, doubled_before=True, doubled_on=month, since=.2)).values()
        said += [reports._words("cash_short", SimpleNamespace(months=m, period=month)) for m in (.2, 1, 1.5, 5.99)]
        said += [reports._words("more_shares", SimpleNamespace(growth=g, period=month)) for g in (1.5, 9.96, 10, 11)]
        for text in said:
            self.write(text)
            with self.subTest(text):
                online.export(self.root / "out", **self.places)
                shutil.rmtree(self.root / "out")
        base = {"ticker": "AA", "usual": .2056, "session": "2026-12-01", "similar": None, "signs": []}
        results = [base | {"state": s} for s in ("no_prices", "too_little_history", "old_prices", "checked")]
        results += [base | {"state": "not_covered", "reason": r} for r in check.OUTSIDE]
        results += [base | {"state": "checked", "signs": [{"fell": .5}]}] + [base | {"state": "checked", "similar": {"fell": 1.0}, "similar_past": n} for n in (0, 1, 2)]
        results += [r | {"sudden": True, "jumped": True} for r in results]
        results += [r | {"dear": True} for r in results]
        for result in results:
            self.write(message=check.message(result))
            with self.subTest(result):
                online.export(self.root / "out", **self.places)
                shutil.rmtree(self.root / "out")

    def test_the_whole_example_passes_and_keeps_everything_else(self):
        demo = json.loads((page.DEMO / "ratings.json").read_text(encoding="utf-8"))
        demo.pop("demo")
        names = {t: s["company"] for t, s in demo["stocks"].items()} | {t: name for t, (name, _) in demo["others"].items()}
        before = copy.deepcopy(demo)
        public = shareable.shareable(demo, names)
        self.assertEqual(demo, before)
        self.assertEqual({k: v for k, v in public.items() if k not in ("stocks", "online")}, {k: v for k, v in demo.items() if k != "stocks"})
        for ticker, stock in public["stocks"].items():
            self.assertEqual({k: v for k, v in stock.items() if k != "signs"}, {k: v for k, v in demo["stocks"][ticker].items() if k != "signs"})
            self.assertEqual(len(stock["signs"]), len(demo["stocks"][ticker]["signs"]))

    @unittest.skipUnless(shutil.which("git"), "publishing needs git, which the Docker image leaves out")
    def test_the_branch_holds_only_the_newest_page(self):
        target = self.root / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(target)], check=True)
        real = online._git
        with patch.object(online, "_git", lambda *words, **at: "Someone" if words[0] == "config" and len(words) == 2 else real(*words, **at)):
            online.publish(str(target), **self.places)
            self.write("Jumped 60% in one day")
            online.publish(str(target), **self.places)
        read = lambda *words: subprocess.run(["git", "--git-dir", str(target), *words], capture_output=True, text=True, check=True).stdout  # noqa: E731
        self.assertEqual(read("log", "--format=%s", online.BRANCH).split("\n")[:-1], ["Ratings for 2026-12-24"])
        self.assertIn("Jumped 60%", read("show", f"{online.BRANCH}:data/ratings.json"))

    def test_off_until_switched_on_and_a_failure_is_only_reported(self):
        with patch.object(online, "publish", side_effect=RuntimeError("git push failed")) as push:
            self.assertEqual(online.daily(self.root / "ratings"), "off")
            push.assert_not_called()
            (self.root / "ratings" / online.SWITCH).touch()
            self.assertEqual(online.daily(self.root / "ratings"), "failed (RuntimeError: git push failed)")

    def test_reddit_counts_are_kept_without_risking_the_run(self):
        with patch.object(tracker, "DB_PATH", self.root / "tracker.db"):
            self.assertEqual(cli._count_reddit(), "off")
            (self.root / "tracker.db").touch()
            with patch("pennystock.tracker.collect.collect_reddit", side_effect=[{"tickers": 700, "error": None}, {"tickers": 0, "error": "down"}, OSError("x")]):
                self.assertEqual([cli._count_reddit() for _ in range(3)], [700, "failed (down)", "failed (OSError: x)"])


if __name__ == "__main__":
    unittest.main()
