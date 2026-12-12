"""Умовні приклади не є економічними спостереженнями."""
from datetime import date
import unittest
from src.forecast import forecast, end


class ForecastTest(unittest.TestCase):
    day = date(2025, 12, 12)

    def setUp(self):
        self.rows = []
        for i in range(47):
            d = end(2022*12+i, False).isoformat()
            self.rows.append(dict(code="CPI_YOY", territory="РФ", origin="Тест", source="Тест",
                                  unit="%", methodology="Тест", status="підтверджено",
                                  independent="так", kind="факт", period=d[:7], value=str(i % 12),
                                  published_at=d, retrieved_at=d, verified_at=d))

    def test_calendar_and_units(self):
        for code, unit in (("CPI_YOY", "%"), ("FED_REVENUE", "млн руб."), ("FED_SPEND", "млн руб.")):
            rows = [dict(r, code=code, unit=unit) for r in self.rows]
            result = forecast(rows, self.day)["series"][0]["forecast"]
            self.assertEqual([r["value"] for r in result], list(range(6)))
            self.assertEqual([r["period"] for r in result], [f"2026-0{i}" for i in range(1,7)])
            self.assertTrue(all(r["mae_year"] == 0 and r["trials"] >= 12 for r in result))

    def test_gap_and_gate(self):
        for change in (dict(status="потребує перевірки"), dict(independent="ні"),
                       dict(kind="оцінка"), dict(verified_at="2026-01-01")):
            rows = self.rows[:-1] + [dict(self.rows[-1], **change)]
            self.assertTrue(all("reason" in r for r in forecast(rows, self.day)["series"]))

    def test_revision_not_known_at_cutoff(self):
        extra = dict(self.rows[-1], value="9999", verified_at="2026-01-01")
        self.assertEqual(forecast(self.rows, self.day), forecast(self.rows+[extra], self.day))

    def test_wrong_unit(self):
        self.rows[-1]["unit"] = "млрд руб."
        with self.assertRaises(ValueError):
            forecast(self.rows, self.day)
