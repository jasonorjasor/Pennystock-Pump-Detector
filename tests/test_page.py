"""The page's files: the same answers as the single check, kept honest when prices are missing."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pennystock import background, check, cli, doubling, page
from pennystock.lab import backup, events, forward, market
from test_forward import CUT, DAY, close_of
from test_lab import SESSIONS, history

NAMES = [f"T{k:02d}" for k in range(40)]


def registry(gone=(), flagged=()):
    kinds = dict.fromkeys([*NAMES, "DEAR"], "common_share")
    return {"identities": [{"symbol": s, "issuer": f"{s} Company", "security_type": k, "listing_deficiency": s in flagged} for s, k in kinds.items()],
            "observations": [{"ticker": s, "as_of": "2025-09-12" if s in gone else "2025-09-26"} for s in kinds]}


class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.root = Path(root.name)
        cls.long = pd.concat([history(t, k, len(SESSIONS), .05) for k, t in enumerate(NAMES)], ignore_index=True)
        cls.whole, cls.long = cls.long, cls.long[cls.long.date <= SESSIONS[DAY]]
        events.panel(cls.long[cls.long.date <= SESSIONS[CUT]])[0].to_parquet(cls.root / "panel.parquet")
        forward.freeze(cls.root / "frozen", cls.root)
        cls.model = forward.load(cls.root / "frozen")

    def save(self, folder, bars=None, at=DAY, state=None, **added):
        page.save(self.long if bars is None else bars, NAMES, self.model, state or registry(), self.root / folder, now=close_of(at), **added)
        return [json.loads((self.root / folder / name).read_text(encoding="utf-8")) for name in page.FILES]

    def test_every_stock_gets_the_answer_the_single_check_gives(self):
        flagged = registry(flagged=["T03"])
        ratings, chart = self.save("same", state=flagged, year=self.long)
        listed, checked = {r["symbol"]: r for r in flagged["identities"]}, 0
        for ticker in NAMES:
            def fetch(symbols, start, end, sleep=None):
                return self.long[self.long.ticker.isin(symbols) & self.long.date.ge(start)].reset_index(drop=True), []
            alone, saved = check.check(ticker, self.model, listed, now=close_of(DAY), fetch=fetch), ratings["stocks"][ticker]
            self.assertEqual((saved["state"], saved["message"], saved.get("level")), (alone["state"], check.message(alone), alone.get("level")))
            self.assertEqual([s["text"] for s in saved["signs"]], [s["text"] for s in alone["signs"]])
            self.assertEqual([c for c in chart["closes"][ticker] if c is not None], alone["closes"].Close.round(4).tolist())
            checked += saved["state"] == "checked"
        self.assertEqual(ratings["rated"], checked)
        self.assertGreater(checked, 10)
        for ticker in ratings["riskiest"]:
            stock = ratings["stocks"][ticker]
            self.assertTrue(any(s.get("pitch") for s in stock["signs"]) and stock["fell"] >= .5)
        self.assertTrue(any(s["usual"] != ratings["usual"] for s in ratings["stocks"]["T03"]["signs"]))
        self.assertTrue(all(s.get("year") for s in ratings["stocks"].values() if s["state"] == "checked"))
        self.assertEqual(chart["sessions"][-1], ratings["session"])

    def test_the_risky_list_holds_stocks_that_went_up_not_ones_that_already_crashed(self):
        def stock(fell, *signs, session="2025-09-26", estimate=.6):
            return {"state": "checked", "session": session, "similar": {"fell": fell}, "estimate": estimate, "signs": [{"sign": s} for s in signs]}
        found = {"CRASHED": stock(.81, "crash", "jump"), "SWINGS": stock(.8, "swings"), "UP": stock(.7, "jump"), "HIGHER": stock(.8, "run_up", "volume"),
                 "MILD": stock(.4, "jump"), "OLD": stock(.8, "jump", session="2025-09-25"), "THIN": {"state": "not_covered", "session": "2025-09-26", "similar": None, "signs": [{"sign": "jump"}]}}
        self.assertEqual(page.rising(found, "2025-09-26"), ["HIGHER", "UP"])

    def test_filings_reach_the_page_and_unchecked_stocks_have_no_company_number(self):
        filed = {"through": "2025-09-25", "stocks": {t: {"cik": 7} for t in NAMES[:20]} | {"T03": {"cik": 9, "late": "2025-09-02"}}}
        (plain, _), (ratings, _) = self.save("nofilings"), self.save("filings_on", filed=filed)
        self.assertEqual((plain["filings_through"], ratings["filings_through"]), (None, "2025-09-25"))
        self.assertEqual({t for t, s in ratings["stocks"].items() if "cik" in s}, set(NAMES[:20]))
        self.assertTrue([s for s in ratings["stocks"]["T03"]["signs"] if "report would be late (September 2)" in s["text"] and s["note"]])
        # Nothing else about any other stock changes.
        for ticker in set(NAMES) - {"T03"}:
            self.assertEqual({k: v for k, v in ratings["stocks"][ticker].items() if k != "cik"}, plain["stocks"][ticker])

    def test_shares_left_out_are_explained(self):
        ratings, _ = self.save("others", state=registry(gone=["DEAR"]))
        self.assertEqual(ratings["others"], {"DEAR": ["DEAR Company", "gone"]})
        self.assertEqual(self.save("others")[0]["others"]["DEAR"][1], "price")

    def test_a_stock_whose_prices_did_not_arrive_keeps_its_last_rating_for_a_few_days(self):
        first, _ = self.save("gap", bars=self.long[self.long.date < SESSIONS[DAY]], at=DAY - 1)
        rest = self.long[self.long.ticker != "T01"]
        second, chart = self.save("gap", bars=rest)
        self.assertEqual(second["stocks"]["T01"], first["stocks"]["T01"])
        self.assertEqual(second["stocks"]["T01"]["session"], str(SESSIONS[DAY - 1].date()))
        self.assertIsNone(chart["closes"]["T01"][-1])
        self.assertIsNotNone(chart["closes"]["T01"][-2])
        self.assertEqual(second["stocks"]["T02"]["session"], str(SESSIONS[DAY].date()))
        few = self.long[(self.long.date < SESSIONS[DAY]) | self.long.ticker.isin(["T02", "T03"])]
        self.assertEqual(self.save("few", bars=few)[0]["session"], str(SESSIONS[DAY - 1].date()))
        late, _ = self.save("gap", bars=self.whole[self.whole.ticker.ne("T01") & self.whole.date.le(SESSIONS[DAY + 6])], at=DAY + 6)
        self.assertEqual(late["stocks"]["T01"]["state"], "no_prices")

    def test_nothing_saved_ever_calls_a_stock_safe(self):
        for path in (self.root / "words" / page.FILES[0],):
            self.save("words")
            self.assertNotIn("safe", path.read_text(encoding="utf-8").lower())

    def test_when_no_prices_arrive_the_old_page_stays(self):
        self.save("kept")
        before = (self.root / "kept" / page.FILES[0]).read_bytes()
        with self.assertRaisesRegex(RuntimeError, "nothing was changed"):
            self.save("kept", bars=pd.DataFrame(), at=DAY + 9)
        self.assertEqual((self.root / "kept" / page.FILES[0]).read_bytes(), before)

    def test_a_fresh_copy_is_pointed_to_the_demo_which_matches_the_real_files(self):
        with self.assertRaisesRegex(FileNotFoundError, "page --demo"):
            page.refresh(self.root / "nothing", self.root / "nowhere", fetch=None)
        filed = {"through": "2025-09-25", "stocks": {t: {"cik": 7, "registered": "2025-09-02"} for t in NAMES}}
        stopped = {"T01": {"since": "2025-09-02", "why": "the SEC suspended trading in it"}}
        real, demo = self.save("shape", filed=filed, year=self.long, stopped=stopped, reported={"through": "2025-06-30", "stocks": {t: {} for t in NAMES}}), [json.loads((page.DEMO / name).read_text(encoding="utf-8")) for name in page.FILES]
        self.assertEqual(set(demo[0]), set(real[0]) | {"demo"})
        self.assertEqual(set(demo[1]), set(real[1]))
        allowed = {k for s in real[0]["stocks"].values() for k in s} | {"missing", "dear", "caution", "sudden", "jumped"}
        for ticker, stock in demo[0]["stocks"].items():
            self.assertLessEqual(set(stock), allowed)
            self.assertEqual(len(demo[1]["closes"][ticker]), len(demo[1]["sessions"]))
        self.assertNotIn("safe", json.dumps(demo).lower())
        self.assertEqual({k: type(v) for k, v in demo[0]["halts"].items()}, {k: type(v) for k, v in real[0]["halts"].items()})
        self.assertEqual({frozenset(h) for h in demo[0]["halts"]["stopped"].values()}, {frozenset(stopped["T01"])})
        self.assertEqual(demo[0]["doubling"], check.reference()["doubling"])
        pretend = json.loads((page.DEMO / "trades.json").read_text(encoding="utf-8"))
        for trade in pretend["trades"]:
            self.assertRegex(trade["ticker"], "^MADE[A-Z]$")  # Longer than any real ticker.
            self.assertEqual((trade["path"][pretend["before"]], len(trade["path"])), (1, pretend["before"] + doubling.HOLD + 1))

    def test_the_time_of_the_halt_list_is_kept_and_an_unread_one_is_unknown(self):
        self.assertIsNone(self.save("unread")[0]["halts"])
        ratings, _ = self.save("read", stopped={})
        self.assertEqual(ratings["halts"], {"checked": close_of(DAY).isoformat(timespec="minutes"), "stopped": {}})
        self.assertIsNone(page.saved_halt("T01", self.root / "unread"))
        self.save("read", stopped={"T01": {"since": "2025-09-02", "why": "Stopped"}})
        self.assertEqual(page.saved_halt("T01", self.root / "read"), {"since": "2025-09-02", "why": "Stopped", "checked": str(SESSIONS[DAY].date())})
        self.assertIsNone(page.saved_halt("T02", self.root / "read"))

    def test_a_repeated_price_on_a_day_without_trades_is_not_a_close(self):
        bars = self.long.copy()
        halted = bars.ticker.eq("T01") & bars.date.ge(SESSIONS[DAY - 2])
        bars.loc[halted, "Volume"] = 0
        _, chart = self.save("halted", bars=bars, stopped={})
        self.assertEqual([c is None for c in chart["closes"]["T01"][-4:]], [False, True, True, True])
        self.assertNotIn(None, chart["closes"]["T02"][-4:])

    def test_losing_one_extra_never_costs_the_others(self):
        workspace, day = self.root / "extras" / "workspace", SESSIONS[DAY]
        with patch.object(page.halts, "current", return_value={"T01": {}}), patch.object(background, "update", side_effect=OSError("disk full")):
            added, told = page.extras(self.long, day, workspace, self.root / "extras")
        self.assertEqual((added["year"], added["stopped"], told["halts"], told["filings"]), (None, {"T01": {}}, 1, "not set up"))
        self.assertIn("disk full", told["past_year"])
        with patch.object(page.halts, "current", return_value=None):
            added, told = page.extras(self.long, day, workspace, self.root / "extras", lambda *a: (self.long, []))
        self.assertEqual((set(added["year"].ticker), added["stopped"], told["halts"]), (set(NAMES), None, "unavailable"))

    def test_only_a_rise_is_marked_as_the_part_a_promoter_shows(self):
        bars = self.long.copy()
        jumped = bars.ticker.isin(["T05", "T06"]) & (bars.date == SESSIONS[DAY])
        bars.loc[jumped, ["High", "Close"]] *= 1.6
        ratings, _ = self.save("pitch", bars=bars)
        signs = [s for stock in ratings["stocks"].values() for s in stock["signs"]]
        self.assertTrue(any(s.get("pitch") for s in signs))
        for sign in signs:
            self.assertEqual(sign.get("pitch", False), sign["text"].startswith(("Already up", "Jumped")), sign["text"])

    def test_the_daily_run_feeds_the_page_without_touching_the_live_test(self):
        workspace, folder = self.root / "daily", self.root / "daily_page"
        workspace.mkdir()
        saved = []

        def log(state):
            def run(fetch, **kwargs):
                fetch(NAMES, "2025-01-01", "2025-12-31")
                return {"state": state}
            return run
        key = self.root / "key"
        key.write_text("x")
        (self.root / "filings").mkdir()
        (self.root / "filings" / "contact.txt").write_text("someone@example.test")
        asked, sec = [], {("logged", True): ("failed (URLError)", 1), ("prices_unavailable", True): ("already asked today", 1),
                          ("already_logged", True): (None, 1), ("logged", False): (None, 1)}
        for state, has_key, expected in (("logged", True, 1), ("prices_unavailable", True, 1), ("already_logged", True, 0), ("logged", False, 0)):
            (workspace / "briefing.md").write_text("briefing\n", encoding="utf-8")
            saved.clear()
            with self.subTest(state=state, key=has_key), patch.object(forward, "FORWARD_DIR", self.root / "frozen"), \
                    patch.object(backup, "KEY_FILE", key if has_key else folder / "none"), patch.object(backup, "last_saved", return_value="2025-09-26"), \
                    patch.object(market, "fetch_bars", return_value=(self.long, [])), patch.object(forward, "log_picks", side_effect=log(state)), \
                    patch.object(forward, "load", return_value=self.model), patch("pennystock.discovery.read_registry", return_value=registry()), \
                    patch.object(page, "save", side_effect=lambda *a, **added: saved.append(a) or {"state": "complete"}), \
                    patch.object(background, "update", return_value=self.long), patch.object(page.halts, "current", return_value={}), \
                    patch("urllib.request.urlopen", side_effect=lambda *a, **k: asked.append(a) or (_ for _ in ()).throw(URLError("offline"))):
                status = cli._log_model_picks(workspace)
                self.assertEqual((status["state"], len(saved)), (state, expected))
                # An SEC failure does not stop the page, and a second run on the same day does not ask again.
                self.assertEqual((status.get("filings"), len(asked)), sec[state, has_key])
        with patch.object(forward, "FORWARD_DIR", self.root / "frozen"), patch.object(backup, "KEY_FILE", key), \
                patch.object(backup, "last_saved", return_value="2025-09-26"), patch.object(market, "fetch_bars", return_value=(self.long, [])), \
                patch.object(forward, "log_picks", side_effect=log("logged")), patch.object(page, "save", side_effect=OSError("disk full")), \
                patch.object(background, "update", return_value=self.long), patch.object(page.halts, "current", return_value={}), \
                patch.object(forward, "load", return_value=self.model), patch("pennystock.discovery.read_registry", return_value=registry()):
            status = cli._log_model_picks(workspace)
        self.assertEqual((status["state"], "disk full" in status["page"]), ("logged", True))

    def test_losing_the_extra_download_costs_the_usual_stocks_nothing(self):
        seen = registry()
        for row in seen["observations"]:
            row["latest_price"] = 15.0 if row["ticker"] == "DEAR" else 2.0
        asked = []

        def fetch(names, start, end):
            asked.append(names)
            raise OSError("offline")
        with patch("pennystock.discovery.read_registry", return_value=seen):
            bars, names, told = page.widen(self.long, NAMES, SESSIONS[DAY], self.root, fetch)
        self.assertEqual((asked, names), ([["DEAR"]], sorted([*NAMES, "DEAR"])))
        self.assertIs(bars, self.long)
        self.assertIn("offline", told["above_five"])
        with patch("pennystock.discovery.read_registry", side_effect=OSError("no list")):
            self.assertEqual(page.widen(self.long, NAMES, SESSIONS[DAY], self.root, fetch)[1], NAMES)

    def test_the_server_gives_out_the_page_and_its_own_files_only(self):
        self.save("served")
        (self.root / "served" / "private.json").write_text("{}")
        site = self.root / "site"
        site.mkdir()
        (site / "index.html").write_text("<p>page</p>")
        (site / "app.js").write_text("1")
        with page.server(0, site, self.root / "served") as running:
            threading.Thread(target=running.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{running.server_port}"
            self.assertEqual(urlopen(f"{base}/?stock=T01").read(), b"<p>page</p>")
            self.assertEqual(urlopen(f"{base}/app.js").headers["Content-Type"], "text/javascript")
            self.assertEqual(json.load(urlopen(f"{base}/data/ratings.json"))["session"], str(SESSIONS[DAY].date()))
            with self.assertRaises(HTTPError):  # Missing until `lab reference` has run, and the page copes.
                urlopen(f"{base}/data/trades.json")
            (self.root / "served" / "trades.json").write_text("[]")
            self.assertEqual(json.load(urlopen(f"{base}/data/trades.json")), [])
            for wrong in ("/data/private.json", "/data/../served/private.json", "/data/%2e%2e/frozen/registration.json"):
                with self.assertRaises(HTTPError):
                    urlopen(base + wrong)
            running.shutdown()


if __name__ == "__main__":
    unittest.main()
