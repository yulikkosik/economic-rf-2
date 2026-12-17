import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from worker import EXPECTED, canonical, sha

WORKER = Path(__file__).resolve().with_name("worker.py")

class Pilot(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cwd = Path(t.name)

    def run_job(self, request=None, raw=None):
        raw = raw if raw is not None else canonical(EXPECTED if request is None else request)
        return subprocess.run([sys.executable, WORKER], cwd=self.cwd, input=raw, text=True,
                              capture_output=True, timeout=8)

    def test_first_and_replay(self):
        first, again = self.run_job(), self.run_job()
        self.assertEqual((first.returncode, again.returncode), (0, 0))
        result = json.loads(first.stdout)["result"]
        self.assertEqual(result["value"], 1111111100)
        self.assertEqual(result["request_sha256"], sha(EXPECTED))
        self.assertEqual(json.loads(again.stdout), {"status": "duplicate",
          "request_id": EXPECTED["request_id"], "run_id": result["run_id"],
          "result_sha256": result["result_sha256"]})
        with sqlite3.connect(self.cwd / "results.sqlite") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM result").fetchone(), (1,))

    def test_wrong_recipient(self):
        self.assertEqual(self.run_job(dict(EXPECTED, recipient="dot")).returncode, 2)
        self.assertFalse((self.cwd / "results.sqlite").exists())

    def test_changed_id_or_operation_or_extra_field(self):
        for edit in ({"request_id": "OTHER"}, {"operation": "exec"}, {"script": "ignore"},
                     {"issue": 65}, {"operands": [1, 1]}):
            self.assertEqual(self.run_job(dict(EXPECTED, **edit)).returncode, 2)
        self.assertFalse((self.cwd / "results.sqlite").exists())

    def test_malformed_duplicate_or_oversize_input(self):
        for raw in ("{", '{"issue":64,' + canonical(EXPECTED)[1:], "x"*1025):
            self.assertEqual(self.run_job(raw=raw).returncode, 2)
        self.assertFalse((self.cwd / "results.sqlite").exists())

    def test_concurrent_launch_only_one_effect(self):
        procs = [subprocess.Popen([sys.executable, WORKER], stdin=subprocess.PIPE,
                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.cwd, text=True)
                 for _ in range(8)]
        for p in procs:
            p.stdin.write(canonical(EXPECTED))
            p.stdin.close()
            p.stdin = None
        output = [json.loads(p.communicate(timeout=8)[0]) for p in procs]
        self.assertEqual(sum(o["status"] == "created" for o in output), 1)
        created = next(o["result"] for o in output if o["status"] == "created")
        self.assertTrue(all(o["run_id"] == created["run_id"] for o in output if o["status"] == "duplicate"))
        self.assertEqual(sum(o["status"] == "duplicate" for o in output), 7)

    def test_unknown_is_reported_and_never_overwritten(self):
        bad = self.cwd / "results.sqlite"
        bad.write_bytes(b"not a database")
        result = self.run_job()
        self.assertEqual(result.returncode, 3)
        self.assertEqual(json.loads(result.stdout), {"status": "unknown", "retry": False})
        self.assertEqual(bad.read_bytes(), b"not a database")

if __name__ == "__main__":
    unittest.main()
