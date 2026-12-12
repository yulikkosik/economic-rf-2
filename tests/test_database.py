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

    def test_source_reference_preserved(self):
        save(self.db, ROW)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT OR REPLACE INTO sources VALUES ('тест', 'інше')")
        self.assertEqual(self.db.execute("SELECT reference FROM sources").fetchone()[0],
                         "технічне джерело")

    def test_malformed_number(self):
        for period in ("2021", "2021-Q4", "2022-01"):
            with self.subTest(period=period), self.assertRaises((ValueError, sqlite3.IntegrityError)):
                save(self.db, dict(ROW, period=period, value="1__2"))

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


class IndependentEstimateTests(unittest.TestCase):
    """Синтетичні оцінки одного показника за той самий місяць."""

    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        self.initial = []
        for number in range(1, 4):
            source = f"Тестове джерело {number}"
            register_source(self.db, source, f"Технічний опис {number}")
            row = dict(ROW, code="TEST_INFLATION", indicator="Інфляція (тест)",
                       kind="оцінка", period="2025-03", published_at="2025-04-01",
                       retrieved_at="2025-04-02", source=source, value=str(number),
                       methodology=f"Тестова методика {number}")
            save(self.db, row)
            self.initial.append(row)

    def assert_estimates(self, table, expected):
        actual = self.db.execute(
            f"SELECT source, value, methodology, revision FROM {table}"
        )
        self.assertCountEqual(
            [tuple(record) for record in actual],
            [(row["source"], row["value"], row["methodology"], revision)
             for row, revision in expected],
        )

    def test_all_sources_visible(self):
        for table in ("history", "latest", "observations"):
            with self.subTest(table=table):
                self.assert_estimates(table, [(row, 1) for row in self.initial])

    def test_revision_affects_only_one_source(self):
        first, second, third = self.initial
        revised = dict(second, value="4", methodology="Уточнена тестова методика")
        save(self.db, revised, previous=1)
        current = [(first, 1), (revised, 2), (third, 1)]
        self.assert_estimates("history", current + [(second, 1)])
        for table in ("latest", "observations"):
            with self.subTest(table=table):
                self.assert_estimates(table, current)
