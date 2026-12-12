"""Відхилення змінених звітів навіть за незмінної суми файла джерела."""

import unittest

from src.reconcile import compare


class ReconcileTests(unittest.TestCase):
    row = dict(period="2025-01", value="1", unit="т", status="потребує перевірки",
               published_at="2025-02-01", retrieved_at="2025-02-02")

    def test_modified(self):
        for field, value in (("value", "2"), ("unit", "кг"), ("status", ""),
                             ("retrieved_at", "2024-01-01"), ("period", "2025-03")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare([{**self.row, field: value}], [self.row])

    def test_coverage(self):
        rows = [self.row, dict(self.row, period="2024-12"), dict(self.row, period="2024-11")]
        for sample in ([], rows[::2], rows + rows):
            with self.assertRaises(ValueError):
                compare(sample, rows)
        self.assertEqual(compare(reversed(rows), rows), 3)
