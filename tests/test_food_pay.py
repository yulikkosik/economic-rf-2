import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import food_pay as f


class FoodPayTest(unittest.TestCase):
    def test_reproduce(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            f.main(out)
            for name in ("food_prices.csv", "food_pay.md"):
                self.assertEqual((out / name).read_bytes(), (f.ROOT / "reports" / name).read_bytes())
            with (out / "food_prices.csv").open(encoding="utf-8-sig") as stream:
                rows = list(csv.DictReader(stream))
            text = (out / "food_pay.md").read_text(encoding="utf-8")
        self.assertEqual(len(rows), 16)
        self.assertEqual([r["statistic"] for r in rows[:2]], ["mean", "median"])
        self.assertEqual([r["rub"] for r in rows[-2:]], ["1127", "1235"])
        self.assertEqual(rows[-1]["yoy_pct"], "9.58")
        self.assertEqual(rows[-2]["yoy_pct"], "")
        for phrase in ("-8.3%", "+5% | +9%", "Доплата за класне керівництво",
                       "Венттрейд", "Сибдорсервис"):
            self.assertIn(phrase, text)

    def test_bad_input(self):
        for value in ("-101", "NaN", "", "1,2"):
            with self.assertRaises(ValueError):
                f.change(value)
        for pub, url in [("2026-02-30", f.JUNE), ("2026-06-23", "")]:
            with self.assertRaises(ValueError):
                f.link(pub, url)
