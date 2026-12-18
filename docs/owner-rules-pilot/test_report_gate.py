from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import unittest

from report_gate import MARKER, Reject, load_policy, verify

CHECKED = "2026-12-18T05:40:00Z"
NEXT = "2026-12-18T05:44:00Z"


class Gate(unittest.TestCase):
    def test_winter_kyiv(self):
        verify("Результат\n\n07:44\n", CHECKED, NEXT)

    def test_summer_kyiv(self):
        verify("Результат\n08:44", "2026-07-18T05:40:00Z", "2026-07-18T05:44:00Z")

    def test_reject_missing_invalid_explained_and_utc_footer(self):
        for footer in ("", "Час 07:44", "07:44 ", "25:00", "05:44", "07:44\nДалі"):
            with self.subTest(footer=footer), self.assertRaises(Reject):
                verify("Результат\n" + footer, CHECKED, NEXT)

    def test_reject_past_check(self):
        with self.assertRaisesRegex(Reject, "past"):
            verify("Результат\n07:39", CHECKED, "2026-12-18T05:39:00Z")

    def test_reject_naive_timestamp_and_empty_body(self):
        with self.assertRaisesRegex(Reject, "offset"):
            verify("Результат\n07:44", CHECKED, "2026-12-18T05:44:00")
        with self.assertRaisesRegex(Reject, "body"):
            verify("\n07:44", CHECKED, NEXT)

    def test_policy_reloaded_and_stale_revision_rejected(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "ENGIE.md"
            def save(content):
                b = content.encode("utf-8")
                path.write_bytes(b)
                return hashlib.sha1(b"blob " + str(len(b)).encode() + b"\x00" + b).hexdigest()
            first = save(MARKER)
            self.assertEqual(load_policy(path, first), first)
            second = save("New revision\n" + MARKER)
            with self.assertRaisesRegex(Reject, "revision_mismatch"):
                load_policy(path, first)
            self.assertEqual(load_policy(path, second), second)
            for value in ["Other rules", MARKER + "\n" + MARKER]:
                blob = save(value)
                with self.assertRaisesRegex(Reject, "missing_or_ambiguous"):
                    load_policy(path, blob)
