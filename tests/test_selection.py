"""Умовні послідовності ізольовано від бази проєкту."""
import unittest
from datetime import date, timedelta
from src.selection import prepare, period_info, end, select, evaluate, known


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.start = 2022*12
        self.x = {i:[(end(i, False), i*i % 29)] for i in range(self.start,self.start+54)}
        self.y = {i+1:[(end(i+1, False), 2*v[0][1]+1)] for i,v in self.x.items()}

    def test_stability_and_duplicates(self):
        out = select({"ціль": self.y, "a": self.x, "b": self.x}, "ціль")
        self.assertEqual(out["a"]["group"], "активний")
        self.assertEqual(out["b"]["group"], "резервний")
        self.assertEqual(out["b"]["duplicates"], ["a"])
        self.assertEqual(len(out["a"]["scores"]), 42)
        best = out["a"]["scores"][0]
        self.assertTrue(best["stable"])
        self.assertAlmostEqual(best["gain"], 1)
        self.assertEqual(best["trials"], 30)

    def test_late_release(self):
        late = {i:[(d+timedelta(days=1),v)] for i,((d,v),) in self.x.items()}
        self.assertEqual(evaluate(late,self.y,0,1)["pairs"], 0)
        self.assertEqual(evaluate(late,self.y,1,1)["pairs"], 53)

    def test_future_revision(self):
        before = evaluate(self.x,self.y,0,1)
        self.x[self.start].append((date(2026,12,1), 300))
        self.assertEqual(before,evaluate(self.x,self.y,0,1))
        self.assertEqual(known(self.x,self.start,date(2026,12,1)),300)

    def test_short_and_gap(self):
        del self.x[self.start+1]
        self.assertEqual(evaluate(self.x,self.y,0,1)["pairs"],53)
        out = select({"t":self.y, "x":dict(list(self.x.items())[:15])},"t")
        self.assertEqual(out["x"]["group"], "резервний")

    def test_calendar(self):
        for period, quarterly in (("1991-Q1", True), ("2024-02", False), ("2023-Q4", True)):
            i,d = period_info(period,quarterly)
            self.assertEqual(end(i,quarterly), d)
        for p,q in (("2021-01",False),("1990-Q4",True),("2021-Q1",False)):
            with self.assertRaises(ValueError):
                period_info(p,q)

    def test_gate(self):
        row = dict(status="підтверджено", independent="так", kind="оцінка",
                   code="CPI_YOY", unit="%", territory="РФ", origin="Тест", source="Тест",
                   period="2022-01", value="1", published_at="2022-02-01",
                   retrieved_at="2022-02-02", verified_at="2022-02-03", methodology="Тест")
        day = date(2022,2,3)
        self.assertEqual(len(prepare([row],False,day)),1)
        for edit in (dict(status="потребує перевірки"), dict(independent="ні"),
                     dict(kind="прогноз"), dict(verified_at="2022-02-04")):
            self.assertFalse(prepare([{**row,**edit}], False,day))
        with self.assertRaises(ValueError):
            prepare([row,row],False,day)

    def test_archive(self):
        trend = {i: [(end(i, False), i)] for i in self.x}
        result = select({"y":trend, "x":self.x}, "y")
        self.assertEqual(result["x"]["group"], "архівний")

    def test_invalid_limits(self):
        for lag, h, q in ((7,1,False), (3,1,True), (1.5,1,False), (0,3,True)):
            with self.assertRaises(ValueError):
                evaluate(self.x,self.y,lag,h,q)
        with self.assertRaises(ValueError):
            prepare([],False,date.max)
        with self.assertRaises(ValueError):
            select({"y":{}}, "y")
