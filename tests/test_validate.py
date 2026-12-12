"""Технічні перевірки без фактичних економічних показників."""

import unittest

from src.validate import valid_period, validate_csv, validate_row


class ValidationTests(unittest.TestCase):
    def test_template(self):
        self.assertEqual(validate_csv("data/template.csv"), 0)

    def test_periods(self):
        for period in ("1991-Q1", "2021-Q4", "2022-01", "2023-12"):
            self.assertTrue(valid_period(period), period)
        for period in ("1990-Q4", "2021-12", "2022-Q1", "2021-Q5", "2022-00", "2022-13"):
            self.assertFalse(valid_period(period), period)

    def test_fields(self):
        # Технічний запис існує лише в пам’яті під час тесту.
        row = dict(indicator="тест", period="2022-01", value="0", unit="тест",
                   source="тест", retrieved_at="2024-02-29", confidence="низький")
        validate_row(row)
        for field, invalid in (("source", " "), ("retrieved_at", "2023-02-29"),
                               ("confidence", "?"), ("value", "NaN"), ("period", "2022-Q1")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_row({**row, field: invalid})
