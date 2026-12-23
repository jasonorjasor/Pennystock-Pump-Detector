"""A second computer saves each session's prices, so the live test survives days this one is off.

GitHub runs `capture` after every close and keeps the file. It holds prices, not picks: the frozen
model turns a saved session into picks later, and since neither can change, the picks are the ones
this computer would have logged. GitHub's own upload time shows the prices came before the next open.

The files sit in a public repository and the prices may not be republished, so each one is sealed
with a public key. Only `backup.key`, which never leaves this computer, opens them.
"""
import hashlib
import io
import json
import subprocess
import time
import zipfile
from pathlib import Path

import pandas as pd

from ..calendar import completed_session
from ..storage import ROOT, save_json
from . import forward, market

PUBLIC_KEY = "7e128b78da17458767bce600865e464ff313402192196c392a38ce0af558f970"
KEY_FILE = forward.FORWARD_DIR / "backup.key"
FOLDER = ROOT / "runs" / "backup"
BRANCH = "main"


def make_key(path=KEY_FILE):
    """Create the key pair once. Returns the public half, which belongs in PUBLIC_KEY."""
    from nacl.public import PrivateKey
    path = Path(path)
    if path.exists():
        raise ValueError(f"{path} already exists; replacing it would lock every saved session")
    secret = PrivateKey.generate()
    path.write_text(bytes(secret).hex(), encoding="utf-8")
    return bytes(secret.public_key).hex()


def seal(data, public_key):
    from nacl.public import PublicKey, SealedBox
    return SealedBox(PublicKey(bytes.fromhex(public_key))).encrypt(data)


def unseal(data, key_file=KEY_FILE):
    from nacl.public import PrivateKey, SealedBox
    return SealedBox(PrivateKey(bytes.fromhex(Path(key_file).read_text(encoding="utf-8").strip()))).decrypt(data)


def _listed():
    from ..discovery import fetch_directories
    return sorted(r["symbol"] for r in fetch_directories() if r["security_type"] in market.COMMON)


def capture(out, symbols=None, clock=lambda: pd.Timestamp.now(tz="UTC"), fetch=market.fetch_bars, sleep=time.sleep,
            attempts=3, wait=900, public_key=None):
    """Save the session that just closed as `session.bin`, with a readable `manifest.json` beside it."""
    day = completed_session(now=clock())
    opens = forward.next_open(day)
    names = symbols if symbols is not None else _listed()

    def cheap(*request):
        """Only stocks the live test could use, so completeness is measured on them."""
        bars, missing = fetch(*request)
        if len(bars):
            last = bars.sort_values("date").groupby("ticker").Close.last()
            bars = bars[bars.ticker.isin(last.index[last <= forward.DOWNLOAD_BELOW])]
        return bars, missing

    long, failed, coverage = forward.fetch_session(names, day, opens, clock, cheap, sleep, attempts, wait)
    result = {"session": str(day.date()), "coverage": round(coverage, 3), "chunks_failed": len(failed)}
    if coverage < forward.MIN_COVERAGE:
        return result | {"state": "prices_unavailable"}
    buffer = io.BytesIO()
    long.to_parquet(buffer, index=False)
    stamp = clock()
    if stamp >= opens:
        return result | {"state": "too_late"}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "session.bin").write_bytes(seal(buffer.getvalue(), public_key or PUBLIC_KEY))
    result |= {"state": "saved", "captured_at": stamp.isoformat(), "next_open": opens.isoformat(), "tickers": int(long.ticker.nunique()),
               "rows": len(long), "sha256": hashlib.sha256(buffer.getvalue()).hexdigest()}
    save_json(out / "manifest.json", result)
    return result


def _github(path):
    """Read-only GitHub request through the signed-in `gh` command."""
    done = subprocess.run(["gh", "api", "repos/{owner}/{repo}/" + path], cwd=ROOT, capture_output=True, timeout=120, check=False)
    if done.returncode:
        raise RuntimeError("GitHub did not answer: " + done.stderr.decode(errors="replace").strip()[:200])
    return done.stdout


def _trusted(found):
    """Finished uploads from this repository's own main branch. A pull request from a fork cannot add one."""
    runs = [(a, a["workflow_run"]) for a in found if not a["expired"]]
    return sorted((a for a, run in runs if run["head_branch"] == BRANCH and run["repository_id"] == run["head_repository_id"]),
                  key=lambda a: a["created_at"])


def saved_session(session, key_file=KEY_FILE, github=_github):
    """The first copy of a session GitHub received, or None. First, so there is never a choice between copies."""
    found = _trusted(json.loads(github(f"actions/artifacts?name=session-{session}&per_page=100"))["artifacts"])
    if not found:
        return None
    with zipfile.ZipFile(io.BytesIO(github(f"actions/artifacts/{found[0]['id']}/zip"))) as archive:
        data, manifest = unseal(archive.read("session.bin"), key_file), json.loads(archive.read("manifest.json"))
    if hashlib.sha256(data).hexdigest() != manifest["sha256"] or manifest["session"] != str(session):
        raise ValueError(f"The saved copy of {session} does not match its manifest")
    return {"bars": pd.read_parquet(io.BytesIO(data)), "received_at": pd.Timestamp(found[0]["created_at"]), "sha256": manifest["sha256"],
            "run": found[0]["workflow_run"]["id"]}


def last_saved(github=_github):
    """The newest session GitHub holds, so a backup that quietly stopped is noticed."""
    found = _trusted(json.loads(github("actions/artifacts?per_page=100"))["artifacts"])
    return max((a["name"].removeprefix("session-") for a in found if a["name"].startswith("session-")), default=None)
