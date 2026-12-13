"""Перевірка ізоляції звітів і двох горизонтів на умовних рядах."""
import unittest
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from src.tax30 import end, label, read, report
from tests.test_tax30 import sample

ROOT = Path(__file__).resolve().parents[1]
ISSUED = date(2025, 1, 15)
ASOF = date(2026, 12, 13)


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.rows = read(ROOT / "reports/tax30_research.csv")

    def test_isolation(self):
        result = report(self.rows, ISSUED, ASOF)
        self.assertEqual(len(result["coverage"]), 30)
        self.assertFalse(result["series"])
        for row in self.rows:
            self.assertIn(row["company"], result["coverage"])
            self.assertEqual((row["status"], row["independent"], row["kind"]),
                             ("потребує перевірки", "ні", "дослідження"))

    def test_report_pairs(self):
        editions = defaultdict(list)
        observed = {}
        for r in self.rows:
            self.assertEqual(r["scope"], "група МСФЗ")
            url = urlsplit(r["source"])
            self.assertTrue(url.scheme == "https" and url.hostname and url.path)
            self.assertIn("прибыль", r["locator"])
            self.assertEqual(date.fromisoformat(r["retrieved_at"]), ASOF)
            self.assertRegex(r["edition"], r"^202[345]-H1$")
            editions[r["company"], r["edition"], r["source"]].append(r["period"])
            key = r["company"], r["period"]
            value = r["unit"], Decimal(r["value"])
            self.assertEqual(observed.setdefault(key, value), value)
        self.assertEqual(len(editions), 21)
        self.assertEqual(len(observed), 34)
        for (_, edition, _), periods in editions.items():
            self.assertCountEqual(periods, [edition, f"{int(edition[:4])-1}-H1"])
        self.assertEqual(Counter(p for _, p in observed),
                         {"2022-H1": 2, "2023-H1": 9, "2024-H1": 13, "2025-H1": 10})

    def test_original_units(self):
        factors = {"млн руб.": 1, "млрд руб.": 1000}
        for row in self.rows:
            value = Decimal(row["value"])
            self.assertTrue(value.is_finite() and value > 0)
            if row["unit"] in factors:
                self.assertEqual(Decimal(row["rub_million"]), value * factors[row["unit"]])
            else:
                self.assertIn(row["unit"], ("млн дол. США", "тис. дол. США"))
                self.assertEqual(row["rub_million"], "")

    def test_control_only(self):
        # Зсув на один рік дає ту саму дату прогнозу, що й у звіті.
        for quarterly, expected in [
            (False, [("2025-04", 15, 27), ("2025-07", 18, 30)]),
            (True, [("2025-Q2", 5, 9), ("2025-Q3", 6, 10)]),
        ]:
            rows = sample(quarterly)
            for index, r in enumerate(rows, start=2023 * (4 if quarterly else 12)):
                day = end(index, quarterly).isoformat()
                r.update(period=label(index, quarterly), published_at=day,
                         retrieved_at=day, verified_at=day)
            forecasts = report(rows, ISSUED, ASOF)["series"][0]["forecasts"]
            self.assertEqual([f["months"] for f in forecasts], [3, 6])
            for f, (target, prediction, actual) in zip(forecasts, expected):
                self.assertEqual((f["period"], f["prediction"], f["actual"]),
                                 (target, prediction, actual))
                self.assertEqual(f["error"], prediction - actual)
                self.assertEqual(f["absolute"], abs(prediction - actual))
                self.assertEqual(f["ape_pct"], Decimal(abs(prediction - actual)) / actual * 100)
            rows[0]["verified_at"] = "2025-01-16"
            late = report(rows, ISSUED, ASOF)["series"][0]["forecasts"]
            self.assertTrue(all("prediction" not in f for f in late))
