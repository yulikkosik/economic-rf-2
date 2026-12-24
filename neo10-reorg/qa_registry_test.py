"""Independent registry verification against the owner-approved release fingerprint.

The trusted expected digest is deliberately not read from the potentially mutable manifest
during verification. This test does not define or substitute the rule text.
"""
from pathlib import Path
import hashlib
import json
import re
import unittest

ROOT = Path(__file__).resolve().parent
APPROVED_VERSION = "NEO10-RULES-20261224-2341-R01"
APPROVED_DIGEST = "810667eec9404d2a4383658fa8b12c41677c90c37d186e21e7ba09d2dd4f1cef"


class IndependentRegistryQA(unittest.TestCase):
    def test_pinned_manifest(self):
        manifest = json.loads((ROOT / "rules-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], APPROVED_VERSION)
        self.assertEqual(manifest["sha256"], APPROVED_DIGEST)
        self.assertEqual(manifest["required_ids"], list(range(1, 16)))

    def test_exact_sha256_bytes(self):
        source = (ROOT / "rules.txt").read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), APPROVED_DIGEST)
        self.assertNotIn(b"\r", source, "registry must contain LF, not platform-specific CRLF")
        self.assertTrue(source.endswith(b"\n"))
        self.assertFalse(source.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM alters canonical bytes")
        self.assertEqual(source.decode("utf-8").encode("utf-8"), source)

    def test_order_exactly_1_to_15(self):
        source = (ROOT / "rules.txt").read_text(encoding="utf-8")
        ids = [int(x) for x in re.findall(r"^Правило №(\d+)\.", source, re.MULTILINE)]
        self.assertEqual(ids, list(range(1, 16)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
