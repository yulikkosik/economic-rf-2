"""Ізольовані перевірки без завантажень."""

import csv
import hashlib
import unittest
from unittest.mock import patch

from openpyxl import Workbook

from src import comparisons as c


class Comparisons(unittest.TestCase):
    def setUp(self):
        self.db = c.connect(":memory:")
        self.addCleanup(self.db.close)
        c.setup(self.db)

    def insert(self, raw, received="2025-02-02"):
        meta = dict(c.FILES["india"], published_at="2025-02-01",
                    sha256=hashlib.sha256(raw).hexdigest())
        with patch.dict(c.FILES, india=meta), patch.dict(c.WINDOWS, india=(2025, 1)), self.db:
            return c.store(self.db, "india", raw, received)

    sample = (b"month,flow,country,value_inr,value_usd\n"
              b"2025-01,imports,RUSSIA,,1\n2025-01,exports,RUSSIA,,2\n")

    def test_replay_and_revision(self):
        self.assertEqual(self.insert(self.sample), 2)
        self.assertEqual(self.insert(self.sample, "2025-03-01"), 0)
        with self.assertRaises(ValueError):
            self.insert(self.sample.replace(b",,2", b",,3"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM official_prices").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM mirror_months").fetchone()[0], 2)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_atomic(self):
        for raw in (self.sample.replace(b"usd", b"eur"), self.sample.replace(b"exports", b"imports"),
                    self.sample.replace(b",,2", b",,0"), self.sample.replace(b"01,", b"02,"),
                    self.sample.rsplit(b"\n", 2)[0]):
            with self.assertRaises(ValueError):
                self.insert(raw)
            self.assertFalse(self.db.execute("SELECT * FROM comparisons").fetchall())

    def test_dates_digest_and_origin(self):
        for day in ("2025-01-01", "2025-02-30", "9999-01-01"):
            with self.assertRaises(ValueError):
                self.insert(self.sample, day)
        with self.assertRaises(ValueError):
            c.verify(c.FILES["india"], self.sample, "2025-01-01")
        c.register_source(self.db, c.FILES["india"]["source"], "https://example.com/")
        with self.assertRaises(ValueError):
            self.insert(self.sample)

    def test_us_totals(self):
        sheet = Workbook().active
        sheet.append(["year", "CTY_CODE", "CTYNAME"] +
                     [p+m for p in "IE" for m in c.MONTHS + ["YR"]])
        sheet.append([2026, 4621, "Russia"] + ([1]+[0]*11+[1])*2)
        self.assertEqual([r[2] for r in c.usa(sheet)], [1000000]*2)
        sheet["P2"] = 2
        with self.assertRaises(ValueError):
            list(c.usa(sheet))

    def test_price_label(self):
        book = Workbook()
        sheet = book.active
        sheet.title = "01(2025)"
        sheet["A3"] = "на конец периода, рублей за единицу измерения"
        sheet.append([None, None, *c.PRICES])
        sheet.append([None, None, *(r[2] for r in c.PRICES.values())])
        sheet.append([643, "Российская Федерация", 1, 1, 1, 1])
        self.assertEqual(len(list(c.prices(book, 2025, 1))), 4)
        sheet["C5"] = "кг"
        with self.assertRaises(ValueError):
            list(c.prices(book, 2025, 1))

    def test_reports(self):
        for view, n in (("mirror_months", 70), ("official_prices", 88)):
            with (c.DATA.parent / "reports" / (view + ".csv")).open(encoding="utf8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), n)
            self.assertEqual(len({(r["series"], r["period"], r["reporter"]) for r in rows}), n)
            for r in rows:
                meta = next(m for m in c.FILES.values() if m["url"] == r["url"])
                for field in ("origin", "source", "sha256", "published_at"):
                    self.assertEqual(r[field], meta[field])
                self.assertEqual(r["status"], "потребує перевірки")
                self.assertEqual(r["reporter"] == "RU", view == "official_prices")
                c.check_period(r["period"], "M", c.date.fromisoformat(r["published_at"]))

    def test_reference(self):
        raw = (b"Country Code,Indicator Code,Country Name,Indicator Name,2015,2016\n"
               b"RUS,TM.VAL.MRCH.CD.WT,Russian Federation,Merchandise imports (current US$),1E6,2E6\n")
        info = b'{"indicator":"TM.VAL.MRCH.CD.WT","metadata":"c.i.f. Source: World Trade Organization."}'
        self.assertEqual(c.import_reference(raw, info), {"2015": 1, "2016": 2})
        with self.assertRaises(ValueError):
            c.import_reference(raw, info.replace(b"c.i.f.", b"f.o.b."))
