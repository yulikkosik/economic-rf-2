"""Перевірки каталогу без запису економічних даних на диск."""

import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.catalog import PATH, load_catalog, partner_group, save_observation, trade_methodology
from src.database import connect, register_source

ROW = dict(code="CPI_YOY", period="2025-03", territory="РФ", source="А",
           value="0", kind="оцінка", confidence="низький", methodology="тест",
           published_at="2025-04-01", retrieved_at="2025-04-02")


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        for source in "АБВ":
            register_source(self.db, source, f"Тест {source}")

    def write(self, previous=0, **fields):
        return save_observation(self.db, self.catalog, dict(ROW, **fields), previous=previous)

    def test_catalog(self):
        self.assertGreaterEqual(len(self.catalog), 31)
        for code, category in (("GAS_OUTPUT", "energy"), ("REFINING", "fuel"),
                               ("IMPORT", "trade"), ("SANCTION_ADD", "sanctions")):
            self.assertEqual(self.catalog[code]["category"], category)

    def test_invalid_catalog(self):
        text = PATH.read_text(encoding="utf-8")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.csv"
            for old, new in (("code|", "id|"), ("CPI_YOY", "GDP_REAL"), ("|M|", "|X|"),
                             ("|РФ|", "||"), ("|fuel|", "|energy|"), ("ANOMALY", "OTHER"),
                             ("|Посередник|", "|РФ|"), ("OFAC; OpenSanctions", "OFAC")):
                path.write_text(text.replace(old, new), encoding="utf-8")
                with self.subTest(old=old), self.assertRaises(ValueError):
                    load_catalog(path)

    def test_versions(self):
        for source in "АБВ":
            self.write(source=source, methodology=source)
        self.write(source="Б", previous=1, methodology="Б", value="1")
        for view in ("latest", "observations"):
            rows = self.db.execute(f"SELECT source, methodology, value FROM {view}")
            self.assertCountEqual(list(map(tuple, rows)), [("А","А","0"), ("Б","Б","1"), ("В","В","0")])
        self.assertEqual(self.db.execute("SELECT count(*) FROM history").fetchone()[0], 4)
        with self.assertRaises(sqlite3.IntegrityError):
            self.write()

    def test_metadata(self):
        for fields in (dict(code="UNKNOWN"), dict(unit="т"), dict(indicator="інше"),
                       dict(territory="BY"), dict(code="GRAIN"), dict(code="GDP_REAL"),
                       dict(period="2022-Q1"), dict(code="IMPORT", territory="Весь світ")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.write(**fields)
        self.write(period="1991-Q1")
        self.write(code="GRAIN", period="2024")
        self.write(code="REG_RENT", territory="RU-MOW")
        row = self.db.execute("SELECT * FROM latest WHERE code='CPI_YOY'").fetchone()
        self.assertEqual((row["indicator"], row["unit"]), ("Споживча інфляція", "%"))

    def test_routes(self):
        for country in ("BY", "KZ", "GE"):
            for code in ("ANOMALY", "REEXPORT", "VIOLATION"):
                self.write(territory=country, code=code)
        self.assertEqual(self.db.execute("SELECT count(*) FROM observations").fetchone()[0], 9)

    def test_partner_groups(self):
        self.assertEqual(partner_group("BY", members={"BY", "KZ"}), "ЄАЕС")
        self.assertEqual(partner_group("BY", members=set()), "Інші пострадянські країни")
        self.assertEqual(partner_group("FR", members=set()), "Далеке зарубіжжя")
        with self.assertRaises(ValueError):
            partner_group("RU", members=set())

    def test_shipment_details(self):
        entry = dict(origin="XX", dispatch="XX", transit="BY", destination="RU",
                     hs="000000", quantity="0", unit="т", amount="0", currency="USD",
                     document="тест")
        self.write(code="REEXPORT", territory="BY", methodology=trade_methodology("тест", [entry]))
        stored = self.db.execute("SELECT methodology FROM latest").fetchone()[0]
        self.assertEqual(json.loads(stored)["shipments"], [entry])
        with self.assertRaises(ValueError):
            trade_methodology("тест", [dict(entry, document="")])
