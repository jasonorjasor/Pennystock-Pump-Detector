"""Only fingerprints leave the computer, and a missing service costs nothing but time."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from opentimestamps.core.notary import BitcoinBlockHeaderAttestation, PendingAttestation
from opentimestamps.core.timestamp import Timestamp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock.lab import forward, stamp

EARLY, LATE = pd.Timestamp("2026-12-28T22:30Z"), pd.Timestamp("2026-12-30T00:00Z")


class Calendars:
    """Stands in for the public services. `mined` says whether Bitcoin has the fingerprints yet."""
    def __init__(self, down=(), mined=False):
        self.down, self.mined, self.sent = down, mined, []

    def __call__(self, address):
        world = self

        class One:
            def submit(self, digest, timeout=None):
                if address in world.down:
                    raise OSError("offline")
                world.sent.append(digest)
                found = Timestamp(digest)
                found.attestations.add(PendingAttestation(address))
                return found

            def get_timestamp(self, message, timeout=None):
                if not world.mined:
                    raise KeyError("Pending confirmation in Bitcoin blockchain")
                found = Timestamp(message)
                found.attestations.add(BitcoinBlockHeaderAttestation(981628))
                return found
        return One()


class StampTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder, self.proofs = Path(held.name) / "forward", Path(held.name) / "proofs"
        self.folder.mkdir()
        self.log = []
        self.add("2026-12-28", "2026-12-29T14:30:00+00:00")

    def add(self, session, opens):
        entry = {"session": session, "next_open": opens, "picks": 16, "previous": self.log[-1]["seal"] if self.log else "0"}
        self.log.append(entry | {"seal": forward._seal(entry)})
        (self.folder / "log.jsonl").write_text("".join(json.dumps(e) + "\n" for e in self.log))

    def run_it(self, calendars, now=EARLY):
        return stamp.stamp(self.folder, self.proofs, calendars, now)

    def test_only_the_seal_is_sent_and_only_once(self):
        world = Calendars()
        self.assertEqual(self.run_it(world), "1 of 1 sessions stamped, 0 confirmed in Bitcoin, 1 new")
        self.assertEqual(set(world.sent), {bytes.fromhex(self.log[0]["seal"])})
        self.add("2026-12-29", "2026-12-30T14:30:00+00:00")
        world.sent.clear()
        self.run_it(world)
        self.assertEqual(set(world.sent), {bytes.fromhex(self.log[1]["seal"])})

    def test_a_proof_is_completed_once_bitcoin_has_it(self):
        self.run_it(Calendars())
        self.assertIn("0 confirmed", self.run_it(Calendars()))
        self.assertIn("1 confirmed", self.run_it(Calendars(mined=True)))
        # Kept, so the services are not needed again.
        self.assertIn("1 confirmed", self.run_it(Calendars()))

    def test_services_that_are_down_are_skipped_and_tried_again_the_next_day(self):
        self.assertIn("1 of 1", self.run_it(Calendars(down=stamp.CALENDARS[:2])))
        self.add("2026-12-29", "2026-12-30T14:30:00+00:00")
        self.assertEqual(self.run_it(Calendars(down=stamp.CALENDARS)), "1 of 2 sessions stamped, 0 confirmed in Bitcoin, 0 new, 1 not sent and will be tried again")
        self.assertIn("2 of 2", self.run_it(Calendars()))

    def test_a_proof_made_after_the_next_open_says_so(self):
        self.assertIn("1 too late to prove much", self.run_it(Calendars(), now=LATE))

    def test_a_changed_entry_or_a_swapped_proof_is_refused(self):
        self.run_it(Calendars())
        good = (self.folder / "log.jsonl").read_text()
        (self.folder / "log.jsonl").write_text(good.replace('"picks": 16', '"picks": 3'))
        with self.assertRaisesRegex(ValueError, "does not match its seal"):
            self.run_it(Calendars())
        self.log.clear()
        self.add("2026-12-28", "2026-12-29T15:00:00+00:00")
        with self.assertRaisesRegex(ValueError, "belongs to a different entry"):
            self.run_it(Calendars())


if __name__ == "__main__":
    unittest.main()
