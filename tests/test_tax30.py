"""Синтетичні дані лише для перевірки алгоритму."""
from datetime import date
import unittest

from src.tax30 import end, label, report


def sample(q=False):
    year = 4 if q else 12
    rows = []
    for n in range(year*3):
        i = 2022*year+n
        day = end(i, q).isoformat()
        rows.append(dict(company="ММК", code="TAX_PAID", territory="РФ", period=label(i, q),
                         kind="факт", status="підтверджено", independent="так",
                         origin="тест", source="тест", methodology="тест", unit="млн руб.",
                         published_at=day, retrieved_at=day, verified_at=day, value=str(n)))
    return rows


def run_report(rows, asof=date(2025, 1, 1)):
    return report(rows, date(2024, 1, 15), asof)


class TaxTests(unittest.TestCase):
    def test_empty(self):
        result = run_report([])
        self.assertEqual(len(result["coverage"]), 30)
        self.assertFalse(result["series"])

    def test_separate(self):
        row = sample()[0]
        result = run_report([row, dict(row, code="TAX_ACCRUED"), dict(row, independent="ні")])
        self.assertEqual(len(result["series"]), 2)
        self.assertNotIn("prediction", result["series"][0]["forecasts"][0])

    def test_revisions(self):
        rows = sample()
        rows += [dict(rows[n], value="999", verified_at="2024-12-31") for n in (15, 27)]
        a, b = run_report(rows)["series"][0]["forecasts"]
        self.assertEqual((a["prediction"], a["actual"], a["error"]), (15, 27, -12))
        self.assertEqual((b["period"], b["absolute"]), ("2024-07", 12))
        self.assertNotIn("actual", run_report(rows, date(2024, 2, 1))["series"][0]["forecasts"][0])

    def test_quarter_zero(self):
        rows = sample(True)
        rows[9].update(value="0", cause="тест", evidence="посилання")
        a, b = run_report(rows)["series"][0]["forecasts"]
        self.assertEqual((a["period"], b["period"]), ("2024-Q2", "2024-Q3"))
        self.assertIsNone(a["ape_pct"])
        self.assertEqual(a["cause"], "тест")

    def test_gap(self):
        rows = sample()
        del rows[8]
        self.assertNotIn("prediction", run_report(rows)["series"][0]["forecasts"][0])

    def test_bad_data(self):
        row = sample()[0]
        for extra in (row, dict(row, value="NaN"), dict(row, unit="руб.")):
            with self.assertRaises(ValueError):
                run_report([row, extra])
