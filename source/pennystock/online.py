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
from .shareable import shareable
from .storage import DEFAULT_WORKSPACE, ROOT

SWITCH, BRANCH = "online.txt", "gh-pages"
# The exchange codes in Nasdaq's lists, and TradingView's names for them.
EXCHANGES = {"NASDAQ": "NASDAQ", "N": "NYSE", "A": "AMEX"}
# What a built page is made of. Anything else beside it stays on this computer.
PAGE = re.compile(r"index\.html|share\.jpg|assets/[\w-]+\.(js|css|woff2)")


def export(folder, ratings=RATINGS, site=SITE, demo=DEMO, workspace=DEFAULT_WORKSPACE):
    """Everything the public page needs, in a new folder."""
    folder = Path(folder)
    if not (Path(site) / "index.html").exists():
        raise FileNotFoundError("The page is not built yet. Run: npm --prefix web ci, then: npm --prefix web run build")
    if extra := [name for name in (p.relative_to(site).as_posix() for p in Path(site).rglob("*") if p.is_file()) if not PAGE.fullmatch(name)]:
        raise ValueError(f"{extra[0]} is not part of the page, so nothing was published")
    listed = read_registry(workspace)["identities"]
    public = shareable(json.loads((Path(ratings) / "ratings.json").read_text(encoding="utf-8")), {r["symbol"]: r["issuer"] for r in listed})
    venues = {r["symbol"]: EXCHANGES.get(r["venue"]) for r in listed}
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
