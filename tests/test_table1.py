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
            line = "2022-01,6.6,https://worldsteel.org/media/press-releases/2022/january-2022-crude-steel-production/\n"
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
            self.assertEqual(steel["filled_pct"], "46.99")
            self.assertTrue(all(r["confirmed"] == "0" for r in rows))

    def test_steel_2015_yearbook(self):
        values = t.research()
        quarters = [int(values["STEEL", f"2015-Q{i}"]) for i in range(1, 5)]
        self.assertEqual(quarters, [18173, 17485, 17974, 17268])
        self.assertEqual(sum(quarters), 70900)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "steel.csv"
            data = (t.ROOT / "data/history_steel.csv").read_text()
            path.write_text("".join(s for s in data.splitlines(True) if not s.startswith("2015-12,")))
            self.assertNotIn(("STEEL", "2015-Q4"), t.research(path))
            path.write_text(data.replace(t.source_url("2015-01"), t.source_url("2016-01"), 1))
            with self.assertRaises(ValueError):
                t.research(path)

    def test_steel_2016_yearbook(self):
        values = t.research()
        quarters = [int(values["STEEL", f"2016-Q{i}"]) for i in range(1, 5)]
        self.assertEqual(quarters, [17151, 17713, 17589, 18000])
        self.assertEqual(sum(quarters), 70453)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "steel.csv"
            data = (t.ROOT / "data/history_steel.csv").read_text()
            path.write_text("".join(s for s in data.splitlines(True) if not s.startswith("2016-12,")))
            self.assertNotIn(("STEEL", "2016-Q4"), t.research(path))
            path.write_text(data.replace(t.source_url("2016-01"), t.source_url("2017-01"), 1))
            with self.assertRaises(ValueError):
                t.research(path)

    def test_steel_2017(self):
        values = t.research()
        self.assertEqual([values["STEEL", f"2017-Q{i}"] for i in range(1, 5)],
                         ["17953", "17506", "17210", "18180"])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "steel.csv"
            data = (t.ROOT / "data/history_steel.csv").read_text()
            path.write_text("".join(s for s in data.splitlines(True) if not s.startswith("2017-08,")))
            self.assertNotIn(("STEEL", "2017-Q3"), t.research(path))
            path.write_text(data.replace("#page=4", "#page=1"))
            with self.assertRaises(ValueError):
                t.research(path)

    def test_steel_2018(self):
        values = t.research()
        self.assertEqual([values["STEEL", f"2018-Q{i}"] for i in range(1, 5)],
                         ["16550", "18380", "18250", "17570"])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "steel.csv"
            data = (t.ROOT / "data/history_steel.csv").read_text()
            path.write_text("".join(s for s in data.splitlines(True) if not s.startswith("2018-05,")))
            self.assertNotIn(("STEEL", "2018-Q2"), t.research(path))
            path.write_text(data.replace("worldsteel_2018_05.pdf#page=1", "worldsteel_2018_05.pdf#page=3"))
            with self.assertRaises(ValueError):
                t.research(path)

    def test_steel_2019(self):
        values = t.research()
        self.assertEqual([values["STEEL", f"2019-Q{i}"] for i in range(1, 5)],
                         ["16810", "17425", "17675", "17570"])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "steel.csv"
            data = (t.ROOT / "data/history_steel.csv").read_text()
            path.write_text("".join(s for s in data.splitlines(True) if not s.startswith("2019-07,")))
            self.assertNotIn(("STEEL", "2019-Q3"), t.research(path))
            self.assertEqual(t.research(path)["STEEL", "2019-Q4"], "17570")
            path.write_text(data.replace(t.source_url("2019-10"), t.source_url("2020-10")))
            with self.assertRaises(ValueError):
                t.research(path)

    def test_steel_2020(self):
        values = t.research()
        self.assertEqual([values["STEEL", f"2020-Q{i}"] for i in range(1, 5)],
                         ["17465", "16300", "17210", "18015"])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "steel.csv"
            data = (t.ROOT / "data/history_steel.csv").read_text()
            path.write_text("".join(s for s in data.splitlines(True) if not s.startswith("2020-02,")))
            self.assertNotIn(("STEEL", "2020-Q1"), t.research(path))
            for bad in (data.replace("5.615", "5.6"),
                        data.replace("October-2020-crude-", "October-2020-")):
                path.write_text(bad)
                with self.assertRaises(ValueError):
                    t.research(path)

    def test_quarters(self):
        values = t.research()
        self.assertEqual([values["STEEL", f"2021-Q{i}"] for i in range(1, 5)],
                         ["19000", "19500", "18900", "19200"])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing.csv"
            lines = (t.ROOT / "data/history_steel.csv").read_text().splitlines(True)
            path.write_text("".join(line for line in lines if not line.startswith("2021-02,")))
            self.assertNotIn(("STEEL", "2021-Q1"), t.research(path))
            self.assertEqual(t.research(path)["STEEL", "2021-Q2"], "19500")

    def test_period_binding(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "wrong.csv"
            for period, other in [("2021-02", "2021-03"), ("2022-01", "2023-01"),
                                  ("2023-12", "2023-11"), ("2025-08", "2025-09")]:
                path.write_text(f"period,Russia_Mt,url\n{period},6.1,{t.source_url(other)}\n")
                with self.assertRaises(ValueError):
                    t.research(path)

    def test_split(self):
        rows = {r[0]: r for r in t.build(t.load_catalog(), t.research(), {("GRAIN", "2021"): 0})}
        for code, sizes in [("STEEL", (124, 59)), ("GDP_REAL", (124, 19)), ("GRAIN", (31, 4))]:
            self.assertEqual((rows[code][-10], rows[code][-5]), sizes)
        self.assertEqual(rows["STEEL"][-10:], [124, 28, "22.58", 0, "0.00", 59, 58, "98.31", 0, "0.00"])
        self.assertEqual(rows["GRAIN"][-7:-5], [1, "3.23"])

    def test_grain(self):
        values, notes = t.grain()
        self.assertEqual(values, {})
        self.assertEqual([r[0] for r in notes], ["2022", "2023", "2024", "2025"])
        self.assertEqual(t.grain_index(values, "2022"), "")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "grain.csv"
            header = (t.ROOT / "data/history_grain.csv").read_text().splitlines()[0]
            path.write_text(header + "\n" +
                            "2022,2023-01-01,2,estimate,clean,RF,cereals,https://example.org/a\n"
                            "2023,2024-01-01,1.5,estimate,clean,RF,cereals,https://example.org/b\n"
                            "2024,2025-01-01,1,forecast,clean,RF,cereals,https://example.org/c\n"
                            "2025,2026-01-01,1,estimate,unknown,RF,cereals,https://example.org/d\n")
            values, _ = t.grain(path)
            self.assertEqual(values, {("GRAIN", "2022"): "2000", ("GRAIN", "2023"): "1500.0"})
            self.assertEqual(t.grain_index(values, "2022"), "100.00")
            self.assertEqual(t.grain_index(values, "2023"), "75.00")
            self.assertEqual(t.grain_index(values, "2024"), "")
            values["GRAIN", "2022"] = "0"
            self.assertEqual(t.grain_index(values, "2023"), "")
