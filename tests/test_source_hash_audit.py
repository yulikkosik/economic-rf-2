"""Ізольовані тести звірки джерел, без мережевих звернень."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from src.source_hash_audit import check_source, compare_bytes, source_manifest


class SourceHashAuditTests(unittest.TestCase):
    def test_hash_match_and_mismatch(self):
        data = b"example data"
        digest = hashlib.sha256(data).hexdigest()
        self.assertTrue(compare_bytes(data, digest))
        self.assertFalse(compare_bytes(data + b"x", digest))
        ok = check_source("https://example.org/data.csv", {digest}, lambda _: data)
        self.assertTrue(ok["verified_bytes"])
        self.assertEqual(ok["actual_sha256"], digest)
        bad = check_source("https://example.org/data.csv", {digest}, lambda _: b"changed")
        self.assertFalse(bad["verified_bytes"])
        self.assertEqual(bad["error"], "SHA-256 не збігається")

    def test_conflicting_hashes_do_not_fetch(self):
        called = []
        result = check_source("https://example.org/data.csv", {"a" * 64, "b" * 64}, lambda u: called.append(u))
        self.assertFalse(result["verified_bytes"])
        self.assertFalse(called)

    def test_non_https_does_not_fetch(self):
        called = []
        result = check_source("http://example.org/data.csv", {"a" * 64}, lambda u: called.append(u))
        self.assertFalse(result["verified_bytes"])
        self.assertFalse(called)

    def test_manifest_groups_same_url(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.csv"
            path.write_text("url,sha256\nhttps://example.org/data.csv," + "a" * 64 +
                            "\nhttps://example.org/data.csv," + "a" * 64 + "\n", encoding="utf-8")
            manifest = source_manifest((path,))
            self.assertEqual(len(manifest), 1)
            self.assertEqual(manifest["https://example.org/data.csv"]["rows"], 2)


if __name__ == "__main__":
    unittest.main()
