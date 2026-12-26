import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from pennystock import storage


class LockTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name)

    def test_jobs_that_start_together_take_turns(self):
        """On 2026-12-25 the computer woke up late, three tasks started at once, and the daily run gave up."""
        inside, most, failed = [], [], []

        def job():
            try:
                for _ in range(20):
                    with storage.writer_lock(self.folder):
                        inside.append(1)
                        most.append(len(inside))
                        time.sleep(.002)
                        inside.pop()
            except Exception as exc:
                failed.append(repr(exc))
        jobs = [threading.Thread(target=job) for _ in range(3)]
        for t in jobs:
            t.start()
        for t in jobs:
            t.join()
        self.assertEqual((failed, max(most), len(most)), ([], 1, 60))

    def test_a_lock_left_by_a_crash_is_still_reported(self):
        (self.folder / ".writer.lock").write_text("1")
        with patch.object(storage, "WAIT", .2), self.assertRaisesRegex(RuntimeError, "Another writer holds"), storage.writer_lock(self.folder):
            pass
        self.assertTrue((self.folder / ".writer.lock").exists())


if __name__ == "__main__":
    unittest.main()
