import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import table1 as t


class HistoryTests(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(len(set(t.GRID)), 183)
        self.assertEqual(t.GRID[123:125], ("2021-Q4", "2022-01"))
        self.assertEqual((t.GRID[0], t.GRID[-1]), ("1991-Q1", "2026-11"))
        self.assertEqual(len(t.periods("Q")), 143)
        self.assertEqual(t.periods("Q")["2026-Q3"], "2026-09")
        self.assertEqual(len(t.periods("Y")), 35)
        self.assertEqual(t.periods("Y")["2025"], "2025-12")

    def test_no_spreading(self):
        cat = t.load_catalog()
        rows = t.build(cat, {("GRAIN", "2023"): 0, ("GDP_REAL", "2022-Q2"): -2},
                       {("GDP_REAL", "2022-Q2"): -1})
        data = {r[0]: r for r in rows}
        self.assertEqual(data["GRAIN"][6:10], [1, "2.86", 0, "0.00"])
        self.assertEqual(data["GRAIN"][10:].count(""), 182)
        self.assertEqual(data["GDP_REAL"][6:10], [1, "0.70", 1, "0.70"])
        self.assertEqual(data["GDP_REAL"][10 + t.GRID.index("2022-06")], -1)
        for key in [("STEEL", "2023"), ("GDP_REAL", "2026-Q4"), ("GRAIN", "2026")]:
            with self.assertRaises(ValueError):
                t.build(cat, {key: 1}, {})

    def test_duplicate(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "repeat.csv"
            line = "2022-01,6.6,https://worldsteel.org/media/press-releases/example/\n"
            path.write_text("period,Russia_Mt,url\n" + line * 2, encoding="utf8")
            with self.assertRaises(ValueError):
                t.research(path)

    def test_outputs(self):
        with TemporaryDirectory() as directory:
            out = Path(directory)
            t.main(out)
            for name in ("table1.csv", "table1.md"):
                self.assertEqual((out / name).read_bytes(),
                                 (t.ROOT / "reports" / name).read_bytes())
            with (out / "table1.csv").open(encoding="utf-8-sig") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 38)
            steel = next(r for r in rows if r["code"] == "STEEL")
            self.assertEqual(steel["2022-01"], "6600")
            self.assertEqual(steel["2026-11"], "")
            self.assertEqual(steel["filled_pct"], "31.69")
            self.assertTrue(all(r["confirmed"] == "0" for r in rows))
