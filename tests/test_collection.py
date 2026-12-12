"""Перевірки збору на синтетичних файлах без доступу до мережі."""

import hashlib
import io
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import Workbook

from src import collection as c

CSV = b"Country,2017,2018\nRussia,1,2\n"


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.db = c.connect(":memory:")
        self.addCleanup(self.db.close)
        c.initialize(self.db)
        self.catalog = c.load_catalog()

    def ingest(self, key, raw, received="2025-01-01", source="Тест"):
        meta = dict(source=source, sha256=hashlib.sha256(raw).hexdigest(),
                    published_at="2025-01-01")
        codes = {"steel": "STEEL", "gas": "GAS_OUTPUT", "rev": "FED_SPEND IMPORT"}
        registry = {source: dict(url="https://example.invalid/" + source, codes=codes[key])}
        with patch.dict(c.PILOT, {key: meta}), patch.object(c, "providers", return_value=registry):
            with self.db:
                return c.ingest(self.db, key, raw, received, catalog=self.catalog)

    def count(self, table):
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def test_coverage(self):
        catalog = self.catalog
        self.assertEqual(len(catalog), 38)
        self.assertEqual(len({r["category"] for r in catalog.values()}), 14)
        self.assertEqual(set(catalog), {code for p in c.providers().values()
                                       for code in p["codes"].split()})

    def test_replay_and_conflicts(self):
        self.assertEqual(self.ingest("steel", CSV), 2)
        self.assertEqual(self.ingest("steel", CSV), 0)
        self.ingest("steel", CSV.replace(b"1,2", b"1,3"), source="Інше")
        self.assertEqual(self.count("conflicts"), 2)
        self.assertEqual(self.count("annual"), 4)
        self.assertEqual(self.count("history"), 4)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_same_file_is_not_independent(self):
        self.ingest("steel", CSV)
        with self.assertRaisesRegex(ValueError, "Та сама копія"):
            self.ingest("steel", CSV, source="Передрук")
        self.assertEqual(self.count("history"), 2)

    def test_integrity_and_dates(self):
        with self.assertRaises(ValueError):
            c.ingest(self.db, "steel", CSV, "2025-01-01", catalog=self.catalog)
        for day in ("2023-01-01", "2025-02-30", "2999-01-01"):
            with self.assertRaises(ValueError):
                self.ingest("steel", CSV, day)
        with TemporaryDirectory() as folder:
            path = Path(folder)
            (path / c.PILOT["steel"]["sha256"]).write_bytes(CSV)
            with self.assertRaises(ValueError):
                c.download("steel", path)

    def test_calendar(self):
        for period, freq in (("1991-Q1", "M"), ("2022-01", "M"), ("2024-Q3", "Q")):
            c.check_period(period, freq, date(2025, 1, 1))
        for period in ("1990", "2021-01", "2025-01", "2024-13"):
            with self.assertRaises(ValueError):
                c.check_period(period, "M", date(2025, 1, 1))

    def test_missing_and_bad_units(self):
        with patch.object(c, "extract", return_value=[]), self.assertRaises(ValueError):
            self.ingest("steel", CSV)
        with self.assertRaises(ValueError):
            self.ingest("steel", CSV.replace(b"1,2", b"1,"))
        self.catalog["STEEL"]["unit"] = "т"
        with self.assertRaises(ValueError):
            self.ingest("steel", CSV)
        self.assertEqual(self.count("collected"), 0)

    def workbook(self, title, cells):
        book = Workbook()
        sheet = book.active
        sheet.title = title
        for ref, val in cells.items():
            sheet[ref] = val
        stream = io.BytesIO()
        book.save(stream)
        return stream.getvalue()

    def test_secondary_review(self):
        raw = self.workbook("X", dict(D29="RUB bn", D41="Total spending",
            D11="Goods import", E11="USD bn", F4=2015, G4=2016, F29=2015, G29=2016,
            F41=1, G41=2, F11=3, G11=4))
        self.assertEqual(self.ingest("rev", raw), 4)
        self.assertEqual(self.count("review_queue"), 4)
        self.assertEqual(self.count("history"), 0)

    def test_gas_units(self):
        raw = self.workbook("Gas Production - Bcm", dict(A3="Billion cubic metres",
            B3=2023, C3=2024, D3=2024, A34="Russian Federation", B34=1, C34=2, D34=3))
        self.ingest("gas", raw)
        self.assertEqual(self.db.execute("SELECT value FROM annual WHERE period='2024'").fetchone()[0],
                         "2000")

    def test_failed_download_log(self):
        with patch.object(c, "download", side_effect=OSError("немає доступу")), patch("builtins.print"):
            self.assertEqual(c.collect(self.db, Path(".")), 3)
        self.assertEqual(self.count("downloads"), 3)
        self.assertEqual(self.count("history"), 0)

    def test_detailed_observations(self):
        periods = ("1991-Q1", "2022-01", "2024-Q1")
        rows = [("STEEL", p, "1", "тис. т", "тест", "") for p in periods]
        self.catalog["STEEL"]["frequency"] = "Q"
        with patch.dict(c.PERIODS, steel=(periods[0], periods[2])), patch.object(
                c, "extract", return_value=[rows[0], rows[2]]):
            self.ingest("steel", CSV)
        self.catalog["STEEL"]["frequency"] = "M"
        with patch.dict(c.PERIODS, steel=(periods[1],)), patch.object(
                c, "extract", return_value=[rows[1]]):
            self.ingest("steel", CSV)
        self.assertCountEqual([r[0] for r in self.db.execute("SELECT period FROM observations")],
                              periods)
