"""Ізольовані перевірки рівнів доказовості торговельних записів."""

import json
import unittest

from src.catalog import load_catalog, save_observation
from src.database import connect, register_source, save
from tests.test_trade import ENTRY, ROW

REVIEW = dict(document=ENTRY["document"], reviewer="Б", reference="висновок",
              checked_at="2015-10-01", authentic=True, conclusion="REEXPORT")


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        self.catalog = load_catalog()
        for source in "АБ":
            register_source(self.db, source, f"Тест {source}")

    def write(self, code, entries, reviews=None):
        save_observation(self.db, self.catalog, dict(ROW, code=code),
                         shipments=entries, reviews=reviews)

    def test_reference_levels(self):
        bare = ENTRY.copy()
        del bare["document"]
        self.write("IMPORT", [bare, ENTRY])
        details = json.loads(self.db.execute("SELECT methodology FROM latest").fetchone()[0])
        self.assertEqual([e["status"] for e in details["evidence"]],
                         ["без посилання", "лише посилання"])

    def test_text_and_flags_are_not_proof(self):
        for code in ("VIOLATION", "REEXPORT"):
            with self.assertRaises(ValueError):
                self.write(code, [dict(ENTRY, verified=True, review=REVIEW)])
            with self.assertRaises(ValueError):
                save(self.db, dict(ROW, code=code, indicator="тест", unit="т"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM history").fetchone()[0], 0)

    def test_review_binding(self):
        for changes in (dict(reviewer="А"), dict(reviewer="В"), dict(authentic="так"),
                        dict(document="інший"), dict(reference=ENTRY["document"]),
                        dict(checked_at="2015-08-11"), dict(conclusion="VIOLATION")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.write("REEXPORT", [ENTRY], [dict(REVIEW, **changes)])
        with self.assertRaises(ValueError):
            self.write("REEXPORT", [ENTRY, ENTRY], [REVIEW, None])
        with self.assertRaises(ValueError):
            self.write("REEXPORT", [dict(ENTRY, transit="RU")], [REVIEW])
        self.write("REEXPORT", [ENTRY], [REVIEW])
        details = json.loads(self.db.execute("SELECT methodology FROM latest").fetchone()[0])
        self.assertEqual(details["evidence"][0]["review"], REVIEW)

    def test_final_decision(self):
        review = dict(REVIEW, conclusion="VIOLATION", authority="тестовий орган",
                      case="тестова справа", decision_date="2015-09-30", final=True)
        for changes in (dict(final=False), dict(case=""), dict(authority=""),
                        dict(decision_date="2015-10-02")):
            with self.assertRaises(ValueError):
                self.write("VIOLATION", [ENTRY], [dict(review, **changes)])
        self.write("VIOLATION", [ENTRY], [review])
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
