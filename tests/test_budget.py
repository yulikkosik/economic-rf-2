"""Умовні приклади та перевірка збережених ізольованих звітів."""

import csv
import unittest
from datetime import datetime
from decimal import Decimal as D

from src import budget as b


class BudgetTest(unittest.TestCase):
    def test_calendar_reset(self):
        source = {"2025-12": ((D(10), D(12), D(-2)), ""),
                  "2026-01": ((D(1), D(2), D(-1)), ""),
                  "2026-02": ((D(5), D(4), D(1)), "")}
        out = b.derive(source)
        self.assertEqual(out["2026-01"],source["2026-01"][0])
        self.assertEqual(out["2026-02"],(4,2,2))
        self.assertNotIn("2025-12",out)

    def test_gaps(self):
        row = ((D(2),D(1),D(1)),"")
        self.assertEqual(list(b.derive({"2025-01":row,"2025-03":row})),["2025-01"])

    def test_invalid_total(self):
        for triple in (("1","2","1"), ("-1","2","-3"), ("NaN","2","0")):
            with self.assertRaises(ValueError):
                b.derive({"2025-01": (tuple(map(D,triple)), "")})

    def test_headers(self):
        self.assertEqual(b.label(datetime(2025,1,1)),("2025-01",""))
        self.assertEqual(b.label("сен.26 **"),("2026-09","**"))
        self.assertEqual(b.label("июн.26 ***"),("2026-06","***"))
        with self.assertRaises(ValueError):
            b.label("2025 год")

    def test_reports(self):
        for basis in ("month","ytd"):
            with (b.DATA.parent/"reports"/f"budget_{basis}.csv").open(encoding="utf8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([r["period"] for r in rows],b.PERIODS)
            for row in rows[:21]:
                self.assertEqual(row["status"],"потребує перевірки")
                self.assertEqual(row["sha256"],b.SOURCES["month"]["sha256"])
                self.assertEqual(row["unit"],"млрд руб.")
                a,c,s = (D(row[k]) for k in b.FIELDS)
                self.assertLessEqual(abs(a-c-s),D(".001"))
            for row in rows[21:]:
                self.assertEqual(row["status"],"немає даних")
                self.assertFalse(any(row[k] for k in b.FIELDS))

    def test_scope(self):
        with (b.DATA.parent/"reports/budget_comparison.csv").open(encoding="utf8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(sum(r["basis"]=="month" for r in rows),1)
        self.assertEqual(sum(r["comparison"]=="розбіжність" for r in rows),14)
        for row in rows:
            self.assertEqual(D(row["october_edition_bn"])-D(row["earlier_bn"]),D(row["delta_bn"]))

    def test_documentation(self):
        folder = b.DATA.parent/"reports"
        table = (folder/"budget.md").read_text(encoding="utf8").splitlines()
        with (folder/"budget_month.csv").open(encoding="utf8") as f:
            for row in csv.DictReader(f):
                values = [row[k].replace(".", ",") or "—" for k in b.FIELDS]
                self.assertIn("| "+row["period"]+" | "+" | ".join(values)+" |",table)
