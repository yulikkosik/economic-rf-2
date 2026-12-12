"""Перевірки початкової панелі етапу 4."""
import tempfile
import unittest
from pathlib import Path
from src.dashboard import build, read_series, chart, quality_summary, quality_html


class DashboardTests(unittest.TestCase):
    def test_reads_monthly_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "sample.csv"
            file.write_text("series,period,value,unit,status\nA,2025-02,2,млн м³,потребує перевірки\nA,2025-01,1,млн м³,потребує перевірки\n", encoding="utf-8")
            rows = read_series(file, "series", "period", "value", "unit")
            self.assertEqual([x[0] for x in rows[("A", "млн м³")]], ["2025-01", "2025-02"])

    def test_rejects_invalid_period(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "sample.csv"
            file.write_text("series,period,value,unit\nA,2025-13,1,млн м³\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_series(file, "series", "period", "value", "unit")

    def test_rejects_duplicate_month_in_both_readers(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "sample.csv"
            file.write_text(
                "series,period,value,unit,status,confidence\n"
                "A,2025-01,1,од.,потребує перевірки,середній\n"
                "A,2025-01,2,од.,потребує перевірки,середній\n",
                encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Повторний запис місяця"):
                read_series(file, "series", "period", "value", "unit")
            with self.assertRaisesRegex(ValueError, "Повторний запис місяця"):
                quality_summary(file)

    def test_gap_is_not_connected(self):
        rendered = chart("Тест", ("ряд", "од."), [
            ("2025-01", 1.0, "потребує перевірки"),
            ("2025-03", 3.0, "потребує перевірки"),
        ], "#2563eb")
        self.assertIn("Пропущених місяців між першою та останньою датою: 1", rendered)
        self.assertEqual(rendered.count("<polyline"), 2)

    def test_light_grid_on_both_axes(self):
        rendered = chart("Тест", ("ряд", "од."), [("2025-01", 1.0, "потребує перевірки")], "#2563eb")
        self.assertEqual(rendered.count('class="gridline"'), 18)

    def test_quality_counts_gaps_and_statuses(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "sample.csv"
            file.write_text(
                "series,period,value,unit,status,confidence\n"
                "A,2025-01,1,од.,потребує перевірки,середній\n"
                "A,2025-03,2,од.,підтверджено,високий\n",
                encoding="utf-8")
            result = quality_html(quality_summary(file)[("A", "од.")])
            self.assertIn("2/3 місяців (66.7%)", result)
            self.assertIn("підтверджено: 1", result)
            self.assertIn("середній: 1", result)

    def test_generates_offline_html(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dashboard.html"
            count = build(path)
            self.assertGreaterEqual(count, 2)
            content = path.read_text(encoding="utf-8")
            self.assertIn("lang=\"uk\"", content)
            self.assertIn("потребує незалежної перевірки", content)
            self.assertNotIn("https://", content)


if __name__ == "__main__":
    unittest.main()
