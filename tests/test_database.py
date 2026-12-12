"""Ізольовані перевірки сховища на технічних записах."""

import sqlite3
import unittest

from src.database import connect, missing_periods, register_source, save

SERIES = dict(code="TEST", territory="тест", source="тест", kind="факт")
ROW = dict(SERIES, period="2022-01", indicator="тест", value="0", unit="тест",
           published_at="2022-02-01", retrieved_at="2022-02-02",
           confidence="низький", methodology="тест")


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        register_source(self.db, "тест", "технічне джерело")

    def test_registry(self):
        with self.assertRaises(sqlite3.IntegrityError):
            register_source(self.db, "тест", "інше")
        with self.assertRaises(sqlite3.IntegrityError):
            save(self.db, dict(ROW, source="невідоме"))

    def test_history(self):
        save(self.db, ROW)
        with self.assertRaises(sqlite3.IntegrityError):
            save(self.db, ROW)
        with self.assertRaises(ValueError):
            save(self.db, ROW, previous=1)
        save(self.db, dict(ROW, value="1"), previous=1)
        with self.assertRaises(ValueError):
            save(self.db, ROW, previous=1)
        for sql in ("DELETE FROM history", "UPDATE history SET value='2'"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(sql)
        self.assertEqual([r[0] for r in self.db.execute(
            "SELECT value FROM history ORDER BY revision")], ["0", "1"])
        self.assertEqual(self.db.execute("SELECT value FROM observations").fetchone()[0], "1")

    def test_annual(self):
        year = dict(ROW, period="2022")
        save(self.db, year)
        self.assertIsNotNone(self.db.execute("SELECT * FROM annual").fetchone())
        self.assertIsNone(self.db.execute("SELECT * FROM observations").fetchone())
        save(self.db, ROW)
        self.assertIsNone(self.db.execute("SELECT * FROM annual").fetchone())
        self.assertEqual(self.db.execute("SELECT count(*) FROM history").fetchone()[0], 2)
        with self.assertRaises(sqlite3.IntegrityError):
            save(self.db, dict(year, value="1"), previous=1)

    def test_gaps(self):
        save(self.db, dict(ROW, period="2021-Q4"))
        save(self.db, dict(ROW, kind="оцінка"))
        save(self.db, dict(ROW, kind="прогноз"))
        save(self.db, dict(ROW, period="2022"))
        self.assertEqual(missing_periods(self.db, **SERIES, start="2021-Q3", end="2022-02"),
                         ["2021-Q3", "2022-01", "2022-02"])

    def test_missing_fields(self):
        for field in ROW:
            with self.subTest(field=field), self.assertRaises(ValueError):
                save(self.db, dict(ROW, **{field: " "}))

    def test_errors(self):
        for changes in (dict(period="1990"), dict(period="2022-Q1"), dict(period="2021-12"),
                        dict(published_at="2022-02-30"), dict(retrieved_at="2022-01-01"),
                        dict(kind="?"), dict(period="2021", value="NaN"), dict(confidence="?")):
            with self.subTest(changes=changes), self.assertRaises((ValueError, sqlite3.IntegrityError)):
                save(self.db, dict(ROW, **changes))
