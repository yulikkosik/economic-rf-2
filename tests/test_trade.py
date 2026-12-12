"""Перевірка правил торгівлі на ізольованих технічних записах."""

import json
import unittest

from src.catalog import load_catalog, partner_group, save_observation
from src.database import connect, register_source

ENTRY = dict(transaction_date="2015-08-12", origin="FR", dispatch="KG",
             transit="KZ", destination="RU", hs="000000", quantity="0",
             unit="т", amount="0", currency="USD", document="тест")
ROW = dict(code="IMPORT", territory="KG", period="2015-Q3", value="0",
           source="А", published_at="2015-10-01", retrieved_at="2015-10-02",
           kind="оцінка", confidence="низький", methodology="тест")


class TradeTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        self.catalog = load_catalog()
        for source in "АБВ":
            register_source(self.db, source, f"Тест {source}")

    def write(self, entries, previous=0, **changes):
        return save_observation(self.db, self.catalog, dict(ROW, **changes),
                                shipments=entries, previous=previous)

    def test_accession_dates(self):
        for country, before, on in (
            ("BY", "2014-12-31", "2015-01-01"),
            ("KZ", "2014-12-31", "2015-01-01"),
            ("AM", "2015-01-01", "2015-01-02"),
            ("KG", "2015-08-11", "2015-08-12"),
        ):
            with self.subTest(country=country):
                self.assertEqual(partner_group(country, transaction_date=before),
                                 "Інші пострадянські країни")
                self.assertEqual(partner_group(country, transaction_date=on), "ЄАЕС")

    def test_split_period(self):
        before = dict(ENTRY, transaction_date="2015-08-11", group="ЄАЕС")
        self.write([before, ENTRY])
        details = json.loads(self.db.execute("SELECT methodology FROM latest").fetchone()[0])
        self.assertIsNone(details["group"])
        self.assertEqual([s["group"] for s in details["shipments"]],
                         ["Інші пострадянські країни", "ЄАЕС"])

    def test_invalid_dates_and_aggregate(self):
        for value in (None, "2015-09-31", "2015-06-30", "2015-10-01", "20150812"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.write([dict(ENTRY, transaction_date=value)])
        with self.assertRaises(ValueError):
            self.write(None, territory="ЄАЕС", period="2014-Q4")

    def test_route_errors(self):
        for fields in (dict(destination="DE"), dict(dispatch="RU"), dict(origin="ZZ"),
                       dict(transit="KZ>KG"), dict(transit="RU"), dict(transit="KZ>KZ"),
                       dict(origin="RU"), dict(transit="XX"), dict(dispatch="DE")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.write([ENTRY, dict(ENTRY, **fields)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM history").fetchone()[0], 0)

    def test_partner_evidence(self):
        with self.assertRaises(ValueError):
            self.write([ENTRY], territory="KZ")
        self.write([dict(ENTRY, partner_document="договір")], territory="KZ")
        self.write([ENTRY], territory="FR")
        self.write([dict(ENTRY, origin="RU", return_document="документ")])
        with self.assertRaises(ValueError):
            self.write([ENTRY], code="REEXPORT", territory="BY")
        self.write([ENTRY], code="REEXPORT", territory="KZ")

    def test_export_direction(self):
        with self.assertRaises(ValueError):
            self.write([ENTRY], code="EXPORT")
        export = dict(ENTRY, origin="RU", dispatch="RU", destination="KG")
        with self.assertRaises(ValueError):
            self.write([export], code="EXPORT", territory="KZ")
        self.write([export], code="EXPORT")

    def test_independent_versions(self):
        for source in "АБВ":
            self.write([dict(ENTRY, document=source)], source=source)
        self.write([dict(ENTRY, document="уточнення")], previous=1, source="Б")
        for view in ("latest", "observations"):
            rows = self.db.execute(f"SELECT source, methodology FROM {view}")
            self.assertCountEqual([(r[0], json.loads(r[1])["shipments"][0]["document"])
                                   for r in rows], [("А", "А"), ("Б", "уточнення"), ("В", "В")])
        self.assertEqual(self.db.execute("SELECT count(*) FROM history").fetchone()[0], 4)
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
