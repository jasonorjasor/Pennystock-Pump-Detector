"""The stock check as plain files anyone may open, and the push that puts them on GitHub Pages.

Ratings and past rates may be shared. Yahoo's prices may not, so none are quoted, the game
uses made-up stocks, and the chart is TradingView's own, which it lets websites embed. Nothing is published unless `runs/ratings/online.txt` exists.
"""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .discovery import read_registry
from .page import DEMO, RATINGS, SITE
from .storage import DEFAULT_WORKSPACE, ROOT

SWITCH, BRANCH = "online.txt", "gh-pages"
# The exchange codes in Nasdaq's lists, and TradingView's names for them.
EXCHANGES = {"NASDAQ": "NASDAQ", "N": "NYSE", "A": "AMEX"}
LIMITS = re.compile(r"\$(5|250,000)(?![\d.,]*\d)")  # What the check covers, not what a stock costs.
PRICE = re.compile(r"\s*\(?\$\d[\d,.]*\)?")


def shareable(ratings):
    """The ratings without a single price in them."""
    stocks = {t: s | {"signs": [sign | {"text": PRICE.sub("", sign["text"])} for sign in s["signs"]]} for t, s in ratings["stocks"].items()}
    result = ratings | {"online": True, "stocks": stocks}
    said = [s["message"] for s in stocks.values()] + [sign["text"] for s in stocks.values() for sign in s["signs"]]
    if any("$" in LIMITS.sub("", text) for text in said):
        raise ValueError("A price is left in the ratings, so nothing was published")
    return result


def export(folder, ratings=RATINGS, site=SITE, demo=DEMO, workspace=DEFAULT_WORKSPACE):
    """Everything the public page needs, in a new folder."""
    folder = Path(folder)
    if not (Path(site) / "index.html").exists():
        raise FileNotFoundError("The page is not built yet. Run: npm --prefix web ci, then: npm --prefix web run build")
    public = shareable(json.loads((Path(ratings) / "ratings.json").read_text(encoding="utf-8")))
    venues = {r["symbol"]: EXCHANGES.get(r["venue"]) for r in read_registry(workspace)["identities"]}
    public["exchanges"] = {t: venues[t] for t in public["stocks"] if venues.get(t)}
    shutil.copytree(site, folder)
    (folder / "data").mkdir()
    (folder / "data" / "ratings.json").write_text(json.dumps(public, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    shutil.copy(Path(demo) / "trades.json", folder / "data" / "trades.json")
    # Without this file GitHub would run the page through its blog builder.
    (folder / ".nojekyll").touch()
    return {"session": public["session"], "rated": public["rated"]}


def _git(*words, cwd=ROOT):
    done = subprocess.run(["git", *words], cwd=cwd, capture_output=True, text=True, timeout=180)
    if done.returncode:
        raise RuntimeError(f"git {words[0]} failed")
    return done.stdout.strip()


def publish(address=None, **places):
    """Replace the published page. The branch holds one commit, so old ratings do not pile up."""
    address = address or _git("remote", "get-url", "origin")
    who = [_git("config", key) for key in ("user.name", "user.email")]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as held:
        folder = Path(held) / "site"
        made = export(folder, **places)
        _git("init", "-q", "-b", BRANCH, cwd=folder)
        for key, value in (("user.name", who[0]), ("user.email", who[1]), ("core.autocrlf", "false")):
            _git("config", key, value, cwd=folder)
        _git("add", "-A", cwd=folder)
        _git("commit", "-q", "-m", f"Ratings for {made['session']}", cwd=folder)
        _git("push", "-q", "--force", address, BRANCH, cwd=folder)
    return made


def daily(folder=RATINGS):
    """What the daily run calls. Off until the switch file exists, and a failure costs nothing else."""
    if not (Path(folder) / SWITCH).exists():
        return "off"
    try:
        return f"published {publish()['session']}"
    except Exception as exc:
        return f"failed ({type(exc).__name__}: {exc})"
