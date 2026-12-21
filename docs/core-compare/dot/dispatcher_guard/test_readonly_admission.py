"""Offline regression tests for the read-only admission workflow."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[4]
WORKFLOW = ROOT / ".github/workflows/dot-dispatch-queue-readonly.yml"
START = "          python3 -I -B - <<'PY'\n"
END = "          PY\n"
PAYLOAD = "\n".join(line[10:] for line in WORKFLOW.read_text().split(START, 1)[1].split(END, 1)[0].splitlines())

class Admission(unittest.TestCase):
    def check_case(self, raw, valid):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            path = base / "data/admission_queue/registry.json"
            path.parent.mkdir(parents=True)
            path.write_bytes(raw)
            out = base / "outputs"
            sha = "a" * 40
            env = dict(os.environ, QUEUE_REVISION=sha, GITHUB_OUTPUT=str(out))
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-"], input=PAYLOAD,
                cwd=base, env=env, text=True, capture_output=True,
            )
            self.assertEqual(result.returncode == 0, valid, result.stderr)
            self.assertEqual(out.exists(), valid)
            if valid:
                self.assertEqual(out.read_text(), f"approved_count=0\nqueue_revision={sha}\n")
                self.assertIn("dispatches=0", result.stdout)

    def test_empty(self):
        self.check_case(b'{"version":1,"approved":[],"archive":[]}', True)

    def test_nonempty_fails_closed(self):
        for item in (None, False, {}, "", True, "packet", {"path":"packet.json","sha256":"b"*64}):
            with self.subTest(item=item):
                self.check_case(json.dumps({"version":1,"approved":[item]}).encode(), False)
        self.check_case(b'{"version":1,"approved":[1,1]}', False)

    def test_nonfinite_rejected_even_outside_approved(self):
        for token in ("NaN", "Infinity", "-Infinity", "1e999"):
            with self.subTest(token=token):
                self.check_case(f'{{"version":1,"approved":[],"extra":{token}}}'.encode(), False)

    def test_shape_and_duplicate_rejected(self):
        for raw in (b'{"version":true,"approved":[]}', b'{"version":1,"approved":{}}',
                    b'{"version":1,"approved":[],"approved":[]}', b'{"version":1}',
                    bytes([255]), b' ' * 1048577):
            with self.subTest(raw=raw[:80]):
                self.check_case(raw, False)

if __name__ == "__main__":
    unittest.main(verbosity=2)
