"""Nothing with a price in it may be published, and nothing at all until it is switched on."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock import cli, online, tracker


def stock(text, message="AA costs more than $5. It trades less than $250,000 on a typical day."):
    return {"state": "checked", "message": message, "signs": [{"text": text, "fell": .4, "usual": .2}]}


class OnlineTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(held.cleanup)
        self.root = Path(held.name)
        (self.root / "site").mkdir()
        (self.root / "site" / "index.html").write_text("page")
        (self.root / "ratings").mkdir()
        self.places = {"ratings": self.root / "ratings", "site": self.root / "site"}
        listed = {"identities": [{"symbol": "AA", "venue": "A"}, {"symbol": "GONE", "venue": "N"}]}
        registry = patch.object(online, "read_registry", return_value=listed)
        registry.start()
        self.addCleanup(registry.stop)
        self.write("Costs 50 cents a share or less ($0.43)")
        (self.root / "ratings" / "prices.json").write_text('{"closes": "secret"}')
        (self.root / "ratings" / "trades.json").write_text('{"trades": "secret"}')

    def write(self, text, **more):
        (self.root / "ratings" / "ratings.json").write_text(json.dumps({"session": "2026-12-24", "rated": 1, "stocks": {"AA": stock(text, **more)}}))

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

    def test_an_unexpected_price_stops_everything(self):
        for message in ("AA closed at $0.43.", "AA closed at $5.10.", "AA closed at $5,000."):
            self.write("Up 50%", message=message)
            with self.assertRaises(ValueError):
                online.export(self.root / "never", **self.places)
        self.assertFalse((self.root / "never").exists())

    @unittest.skipUnless(shutil.which("git"), "publishing needs git, which the Docker image leaves out")
    def test_the_branch_holds_only_the_newest_page(self):
        target = self.root / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(target)], check=True)
        real = online._git
        with patch.object(online, "_git", lambda *words, **at: "Someone" if words[0] == "config" and len(words) == 2 else real(*words, **at)):
            online.publish(str(target), **self.places)
            self.write("Up 60%")
            online.publish(str(target), **self.places)
        read = lambda *words: subprocess.run(["git", "--git-dir", str(target), *words], capture_output=True, text=True, check=True).stdout  # noqa: E731
        self.assertEqual(read("log", "--format=%s", online.BRANCH).split("\n")[:-1], ["Ratings for 2026-12-24"])
        self.assertIn("Up 60%", read("show", f"{online.BRANCH}:data/ratings.json"))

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
