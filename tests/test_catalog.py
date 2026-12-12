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
                if code == "ANOMALY":
                    self.write(territory=country, code=code)
                else:
                    with self.assertRaises(ValueError):
                        self.write(territory=country, code=code)
        self.assertEqual(self.db.execute("SELECT count(*) FROM observations").fetchone()[0], 3)

    def test_partner_groups(self):
        self.assertEqual(partner_group("BY", transaction_date="2025-03-01"), "ЄАЕС")
        self.assertEqual(partner_group("BY", transaction_date="2014-12-31"), "Інші пострадянські країни")
        self.assertEqual(partner_group("FR", transaction_date="2014-12-31"), "Далеке зарубіжжя")
        with self.assertRaises(ValueError):
            partner_group("RU", transaction_date="2014-12-31")

    def test_shipment_details(self):
        entry = dict(transaction_date="2025-03-10", origin="FR", dispatch="DE", transit="BY", destination="RU",
                     hs="000000", quantity="0", unit="т", amount="0", currency="USD",
                     document="тест")
        self.write(code="ANOMALY", territory="BY", methodology=trade_methodology("тест", [entry]))
        stored = self.db.execute("SELECT methodology FROM latest").fetchone()[0]
        self.assertEqual(json.loads(stored)["shipments"], [dict(entry, group="ЄАЕС")])
        with self.assertRaises(ValueError):
            trade_methodology("тест", [dict(entry, document="")])


class ExtendedCatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        register_source(self.db, "А", "технічне джерело")

    def test_quarter_history_and_gaps(self):
        from src.database import missing_periods

        row = dict(ROW, code="GDP_REAL", period="2025-Q1")
        save_observation(self.db, self.catalog, dict(row, period="2021-Q4"))
        save_observation(self.db, self.catalog, row)
        save_observation(self.db, self.catalog, dict(row, methodology="уточнення"), previous=1)
        periods = self.db.execute("SELECT period,revision FROM observations")
        self.assertCountEqual(list(map(tuple, periods)), [("2021-Q4", 1), ("2025-Q1", 2)])
        series = {key: row[key] for key in ("code", "territory", "source", "kind")}
        self.assertEqual(missing_periods(self.db, **series, start="2024-Q4", end="2025-Q2"),
                         ["2024-Q4", "2025-Q2"])
        for period in ("2025-Q0", "2025-Q5", "2025-01"):
            with self.assertRaises(ValueError):
                save_observation(self.db, self.catalog, dict(row, period=period))

    def test_new_indicators(self):
        for code in ("FED_REVENUE", "M2_RUB", "CORP_FAILURES", "CORP_DEBT",
                     "BANK_LCR", "CASH_WITHDRAWALS", "ENERGY_OUTAGE"):
            with self.subTest(code=code):
                period = "2025-Q1" if code in {"CORP_DEBT", "BANK_LCR"} else "2025-03"
                territory = "RU-MOW" if code == "ENERGY_OUTAGE" else "РФ"
                save_observation(self.db, self.catalog, dict(ROW, code=code, period=period,
                                                             territory=territory))
        self.assertEqual(self.db.execute("SELECT count(*) FROM observations").fetchone()[0], 7)

    def test_partner_records(self):
        entry = dict(transaction_date="2025-03-10", origin="FR", dispatch="DE", transit="PL>BY", destination="RU",
                     hs="000000", quantity="0", unit="т", amount="0", currency="USD",
                     document="тест")
        for partner in ("BY", "KZ", "DE", "GE"):
            row = dict(ROW, territory=partner, code="IMPORT")
            save_observation(self.db, self.catalog, row, shipments=[dict(entry, partner_document="договір")])
        save_observation(self.db, self.catalog, dict(ROW, territory="ЄАЕС", code="IMPORT"))
        row = dict(ROW, territory="BY", code="IMPORT")
        save_observation(self.db, self.catalog, row, previous=1,
                         shipments=[dict(entry, transit="без транзиту", partner_document="договір")])
        records = dict(self.db.execute("SELECT territory,methodology FROM observations"))
        self.assertEqual(len(records), 5)
        self.assertEqual(json.loads(records["KZ"])["shipments"],
                         [dict(entry, group="ЄАЕС", partner_document="договір")])
        self.assertEqual(json.loads(records["BY"])["shipments"][0]["transit"], "без транзиту")
        for partner, group in (("BY", "ЄАЕС"), ("KZ", "ЄАЕС"), ("DE", "Далеке зарубіжжя"),
                               ("GE", "Інші пострадянські країни")):
            details = json.loads(records[partner])
            self.assertEqual((details["partner"], details["group"]), (partner, group))

    def test_invalid_partner_records(self):
        row = dict(ROW, territory="DE", code="EXPORT")
        entry = dict(transaction_date="2025-03-10", origin="RU", dispatch="RU", transit="BY", destination="DE",
                     hs="000000", quantity="0", unit="т", amount="0", currency="USD",
                     document="тест")
        for changes in (dict(origin=""), dict(dispatch="DEU"), dict(transit="BY>"),
                        dict(destination="1")):
            with self.assertRaises(ValueError):
                save_observation(self.db, self.catalog, row,
                                 shipments=[dict(entry, **changes)])
        with self.assertRaises(ValueError):
            save_observation(self.db, self.catalog, row)
        save_observation(self.db, self.catalog, row, shipments=[entry])

    def test_reopen_mixed_calendar(self):
        from contextlib import closing

        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.sqlite3"
            with closing(connect(path)) as db, db:
                register_source(db, "А", "технічне джерело")
                for period in ("2021-Q4", "2022-01"):
                    save_observation(db, self.catalog, dict(ROW, period=period))
            with closing(connect(path)) as db, db:
                save_observation(db, self.catalog, dict(ROW, code="GDP_REAL", period="2025-Q1"))
            with closing(connect(path)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
                self.assertCountEqual([r[0] for r in db.execute("SELECT period FROM observations")],
                                      ["2021-Q4", "2022-01", "2025-Q1"])
