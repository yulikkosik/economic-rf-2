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

    def test_error_without_data(self):
        with self.assertRaisesRegex(ValueError, "Помилка API: invalid"):
            self.check({"error": "invalid"})

    def test_invalid_values(self):
        for value in (float("nan"), float("inf"), float("-inf"), -1, -0.01, True, "0", None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "primaryValue"):
                self.check({"data": [dict(self.record, primaryValue=value)]})

    def test_zero(self):
        self.assertEqual(self.check({"data": [dict(self.record, primaryValue=0)]}), 1)

    def test_reordered_duplicate(self):
        duplicate = dict(reversed(list(self.record.items())))
        with self.assertRaisesRegex(ValueError, "дублікат"):
            self.check({"data": [self.record, duplicate]})

    def test_distinct_rows(self):
        rows = [dict(self.record, customsCode=code) for code in ("C01", "C02")]
        self.assertEqual(self.check({"data": rows}), 2)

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

    def test_repeat_snapshot(self):
        raw = json.dumps({"data": [self.record]}).encode()
        url = build_url("202301")
        with tempfile.TemporaryDirectory() as folder:
            path = save_snapshot(raw, folder, url, 1)
            original = path.with_suffix(".passport.json")
            first = original.read_bytes()
            for _ in range(2):
                self.assertEqual(save_snapshot(raw, folder, url + "&format=JSON", 1), path)
            self.assertEqual(original.read_bytes(), first)
            self.assertEqual(path.read_bytes(), raw)
            repeats = list(Path(folder).glob(path.stem + ".*.passport.json"))
            self.assertEqual(len(repeats), 2)
            for repeat in repeats:
                passport = json.loads(repeat.read_bytes())
                self.assertEqual(passport["request_url"], url + "&format=JSON")
                self.assertEqual(passport["raw_sha256"], path.stem)
                self.assertEqual(passport["raw_filename"], path.name)

if __name__ == "__main__":
    unittest.main()
