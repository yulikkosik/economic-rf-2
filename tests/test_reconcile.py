"""Відхилення змінених звітів навіть за незмінної суми файла джерела."""

import unittest

from src.reconcile import compare


class ReconcileTests(unittest.TestCase):
    row = dict(period="2025-01", value="1", unit="т", status="потребує перевірки",
               published_at="2025-02-01", retrieved_at="2025-02-02")

    def test_rejects_quarter(self):
        row = dict(self.row, period="2021-Q1")
        with self.assertRaises(ValueError):
            compare([row], [row])

    def test_rejects_invalid_month(self):
        row = dict(self.row, period="2025-13")
        with self.assertRaises(ValueError):
            compare([row], [row])

    def test_rejects_slash_separator(self):
        row = dict(self.row, period="2025/01")
        with self.assertRaises(ValueError):
            compare([row], [row])

    def test_accepts_month_published_after_period(self):
        self.assertEqual(compare([self.row], [self.row]), 1)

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

    def test_invalid_even_if_repeated(self):
        for field, value in (("value", "NaN"), ("value", "-1"), ("value", "abc"),
                             ("source", " "), ("published_at", "2099-01-01")):
            sample = [dict(self.row, **{field: value})]
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare(sample, sample)

    def test_trade_direction(self):
        row = dict(self.row, reporter="US", series="TO_RU", unit="дол. США")
        for change in (dict(series="FROM_RU"), dict(reporter="IN"), dict(unit="млн дол.")):
            with self.assertRaises(ValueError):
                compare([{**row, **change}], [row])

    def test_unfinished_period(self):
        for change in (dict(published_at="2025-01-01"), dict(period="2025"),
                       dict(published_at="20250201")):
            rows = [{**self.row, **change}]
            with self.assertRaises(ValueError):
                compare(rows, rows)

    def test_duplicate_in_both_inputs(self):
        rows = [self.row, dict(self.row, value="2")]
        with self.assertRaisesRegex(ValueError, "Повтор"):
            compare(rows, rows)
