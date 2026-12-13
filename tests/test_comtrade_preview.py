"""Локальні синтетичні тести завантажувача; не є тестами доступності API."""
import json
import tempfile
import unittest
from pathlib import Path
from scripts.comtrade_preview import build_url, validate, save_snapshot

class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.record = dict(period="202301", reporterCode=276, partnerCode=643,
                           flowCode="M", cmdCode="TOTAL", primaryValue=12.5)

    def check(self, data):
        return validate(data, "202301", "276", "643", "M", "TOTAL")

    def test_url(self):
        url = build_url("202301")
        self.assertIn("period=202301&reporterCode=276&partnerCode=643", url)
        self.assertNotIn("%26", url)

    def test_bad_period(self):
        with self.assertRaises(ValueError):
            build_url("202313")

    def test_valid(self):
        self.assertEqual(self.check({"data": [self.record]}), 1)

    def test_empty(self):
        with self.assertRaisesRegex(ValueError, "НЕ означає"):
            self.check({"data": []})

    def test_error(self):
        with self.assertRaisesRegex(ValueError, "Помилка API"):
            self.check({"error": "invalid", "data": [self.record]})

    def test_mismatch(self):
        with self.assertRaisesRegex(ValueError, "partnerCode"):
            self.check({"data": [dict(self.record, partnerCode=999)]})

    def test_missing_value(self):
        record = dict(self.record)
        del record["primaryValue"]
        with self.assertRaisesRegex(ValueError, "primaryValue"):
            self.check({"data": [record]})

    def test_snapshot(self):
        raw = json.dumps({"data": [self.record]}).encode()
        with tempfile.TemporaryDirectory() as folder:
            path = save_snapshot(raw, folder, build_url("202301"), 1)
            self.assertEqual(path.read_bytes(), raw)
            passport = json.loads(Path(folder, path.stem + ".passport.json").read_text())
            self.assertEqual(passport["raw_sha256"], path.stem)

if __name__ == "__main__":
    unittest.main()
