"""Автономні перевірки маршрутів, походження і результатів звірки."""

import csv
import hashlib
import unittest
from datetime import date
from unittest.mock import patch

from src import routes as r
from src.collection import PILOT, fetch, ingest, load_catalog

LNG = ("month,origin,originGroup,valueTonnes,valueMcm\n"
       "2025-01-31,Russia,Russia,1000,1.38\n").encode()


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.db = r.connect(":memory:")
        self.addCleanup(self.db.close)
        r.prepare(self.db)

    def test_monthly_validation(self):
        for data in (LNG + LNG.splitlines(True)[1], LNG.replace(b"31,", b"30,"),
                     LNG.replace(b"1.38", b"138"), LNG.replace(b"1.38", b"NaN"),
                     LNG.replace(b"valueMcm", b"valueBcm"), LNG.replace(b"Russia", b"Other")):
            with self.subTest(data=data), self.assertRaises(ValueError):
                r.aggregate("lng", data, "2025-01", "2025-01")

    def test_daily_completeness(self):
        raw = "dates,Russia,Turkstream\n" + "".join(
            f"{day:02}/02/2025,2,1\n" for day in range(1, 29))
        self.assertEqual(r.aggregate("pipe", raw.encode(), "2025-02", "2025-02"), {"2025-02": 28})
        for data in (raw[:-16], raw + raw.splitlines()[1], raw.replace(",2,1", ",2,3"),
                     raw.replace(",2,1", ",2,")):
            with self.assertRaises(ValueError):
                r.aggregate("pipe", data.encode(), "2025-02", "2025-02")

    def test_idempotence(self):
        meta = dict(r.FILES["lng"], sha256=hashlib.sha256(LNG).hexdigest(),
                    published_at="2025-02-01")
        with patch.dict(r.FILES, lng=meta), patch.dict(r.BOUNDS, lng=("2025-01", "2025-01")):
            for received in ("2025-01-31", "2025-02-30", "2999-01-01", "20250201"):
                with self.assertRaises(ValueError):
                    r.store(self.db, "lng", LNG, received)
            with self.assertRaises(ValueError):
                r.store(self.db, "lng", LNG + b" ", "2025-02-01")
            self.assertEqual(r.store(self.db, "lng", LNG, "2025-02-01"), 1)
            self.assertEqual(r.store(self.db, "lng", LNG, "2025-02-02"), 0)
            self.assertEqual(self.db.execute("SELECT retrieved_at FROM route_months").fetchone()[0],
                             "2025-02-01")
            self.db.execute("UPDATE route_months SET unit=unit, value='1'")
            with self.assertRaises(ValueError):
                r.store(self.db, "lng", LNG, "2025-02-02")

    def test_source_binding(self):
        for changes in (dict(url="https://example.invalid/file"), dict(sha256="../x"),
                        dict(url=r.FILES["lng"]["url"].replace("259d64c7", "main"))):
            with self.assertRaises(ValueError):
                fetch(dict(r.FILES["lng"], **changes), None)
        meta = dict(PILOT["steel"], url="https://example.invalid",
                    sha256=hashlib.sha256(LNG).hexdigest())
        with patch.dict(PILOT, steel=meta), self.assertRaisesRegex(ValueError, "походження"):
            ingest(self.db, "steel", LNG, "2025-01-01", catalog=load_catalog())

    def test_review_binding(self):
        with self.assertRaises(ValueError):
            r.apply_checks(self.db)
        with (r.DATA.parent / "reports/audited.csv").open(encoding="utf8") as stream:
            rows = list(csv.DictReader(stream))
        for row in rows:
            self.db.execute("INSERT OR IGNORE INTO sources VALUES (:source,:url)", row)
            self.db.execute("""INSERT INTO collected VALUES
                (:code,:period,:territory,:value,:unit,:source,:url,:published_at,
                 :retrieved_at,:methodology,:confidence,:sha256,:reason)""", row)
        r.apply_checks(self.db)
        r.apply_checks(self.db)
        actual = self.db.execute("SELECT * FROM audited ORDER BY code,period")
        self.assertEqual([dict(row) for row in actual], rows)
        self.assertEqual(len(rows), 8)
        self.db.execute("UPDATE collected SET value='0'")
        with self.assertRaises(ValueError):
            r.apply_checks(self.db)

    def test_report_provenance(self):
        with (r.DATA.parent / "reports/route_months.csv").open(encoding="utf8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 33)
        self.assertEqual(len({(x["series"], x["period"]) for x in rows}), len(rows))
        for row in rows:
            meta = r.FILES[row["series"]]
            for key in ("source", "url", "sha256", "origin", "published_at"):
                self.assertEqual(row[key], meta[key])
            self.assertLessEqual(date.fromisoformat(row["published_at"]),
                                 date.fromisoformat(row["retrieved_at"]))
            self.assertEqual(row["unit"], "млн м³")
