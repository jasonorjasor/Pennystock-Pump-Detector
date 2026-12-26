"""Prove when each live test entry existed, without asking anyone to trust this computer.

Every entry's seal, a SHA-256 fingerprint, goes to two public OpenTimestamps calendars, which write it into a
Bitcoin block within hours. Nothing else is sent. A fingerprint does not reveal the picks, and each entry holds
the seal of the one before it. The proofs stay in `runs/proofs`, where any OpenTimestamps tool can check them.
"""
import hashlib
import json
from pathlib import Path

import pandas as pd

from ..storage import ROOT, atomic_bytes
from . import forward

PROOFS = ROOT / "runs" / "proofs"
CALENDARS = ("https://a.pool.opentimestamps.org", "https://a.pool.eternitywall.com", "https://b.pool.opentimestamps.org")
ENOUGH, TIMEOUT = 2, 15


def _calendar(address):
    from opentimestamps.calendar import RemoteCalendar
    return RemoteCalendar(address)


def _read(path):
    from opentimestamps.core.serialize import BytesDeserializationContext
    from opentimestamps.core.timestamp import DetachedTimestampFile
    return DetachedTimestampFile.deserialize(BytesDeserializationContext(path.read_bytes()))


def _save(path, stamp):
    from opentimestamps.core.op import OpSHA256
    from opentimestamps.core.serialize import BytesSerializationContext
    from opentimestamps.core.timestamp import DetachedTimestampFile
    held = BytesSerializationContext()
    DetachedTimestampFile(OpSHA256(), stamp).serialize(held)
    atomic_bytes(path, held.getbytes())


def _send(seal, calendar):
    """A new proof from the first calendars that answer, or None."""
    from opentimestamps.core.timestamp import Timestamp
    stamp, got = Timestamp(bytes.fromhex(seal)), 0
    for address in CALENDARS:
        try:
            stamp.merge(calendar(address).submit(stamp.msg, timeout=TIMEOUT))
            got += 1
        except Exception:  # noqa: S112 - another calendar may answer, and tomorrow's run tries again
            continue
        if got == ENOUGH:
            break
    return stamp if got else None


def _parts(stamp):
    yield stamp
    for after in stamp.ops.values():
        yield from _parts(after)


def _confirmed(stamp):
    from opentimestamps.core.notary import BitcoinBlockHeaderAttestation
    return any(isinstance(a, BitcoinBlockHeaderAttestation) for _, a in stamp.all_attestations())


def _complete(stamp, calendar):
    """Ask the calendars for the Bitcoin part of a proof that is still waiting for it."""
    from opentimestamps.core.notary import PendingAttestation
    for part in list(_parts(stamp)):
        for waiting in [a for a in part.attestations if isinstance(a, PendingAttestation)]:
            try:
                part.merge(calendar(waiting.uri).get_timestamp(part.msg, timeout=TIMEOUT))
            except Exception:  # noqa: S112 - not in a block yet, or offline
                continue
    return _confirmed(stamp)


def stamp(folder=forward.FORWARD_DIR, proofs=PROOFS, calendar=_calendar, now=None):
    """Stamp every entry that has no proof yet, and complete older proofs. Safe to run again at any time."""
    proofs, now = Path(proofs), now or pd.Timestamp.now(tz="UTC")
    log, new, late, confirmed, unsent = forward.entries(folder), 0, 0, 0, 0
    for entry in log:
        said = json.dumps({k: v for k, v in entry.items() if k != "seal"}, sort_keys=True).encode()
        if hashlib.sha256(said).hexdigest() != entry["seal"]:
            raise ValueError(f"The entry for {entry['session']} does not match its seal")
        path = proofs / f"{entry['session']}.json.ots"
        if path.exists():
            proof = _read(path)
            if proof.file_digest.hex() != entry["seal"]:
                raise ValueError(f"The proof for {entry['session']} belongs to a different entry")
            if not _confirmed(proof.timestamp) and _complete(proof.timestamp, calendar):
                _save(path, proof.timestamp)
            confirmed += _confirmed(proof.timestamp)
            continue
        found = _send(entry["seal"], calendar)
        if found is None:
            unsent += 1
            continue
        atomic_bytes(proofs / f"{entry['session']}.json", said)
        _save(path, found)
        new += 1
        # A proof made after the next open does not show the picks came before the results.
        late += now >= pd.Timestamp(entry["next_open"])
    return f"{len(log) - unsent} of {len(log)} sessions stamped, {confirmed} confirmed in Bitcoin, {new} new" + (f", {late} too late to prove much" if late else "") + (f", {unsent} not sent and will be tried again" if unsent else "")
