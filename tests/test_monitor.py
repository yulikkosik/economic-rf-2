"""Перевірки із синтетичними прикладами без економічних спостережень."""
import json
import unittest
from datetime import datetime, date
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from src import monitor as m
from src.collection import retry


class MonitorTests(unittest.TestCase):
    def test_slots(self):
        for day, hour in (("2026-03-29", 3), ("2026-10-25", 4)):
            for shift, end in ((0, "06"), (12, "18")):
                for delay in (0, 1, 3):
                    stamp = f"{day}T{hour+shift+delay:02}:31:00+00:00"
                    self.assertEqual(m.slot(datetime.fromisoformat(stamp)), day+"-"+end)
        self.assertEqual(m.slot(datetime.fromisoformat("2026-01-01T01:00:00+00:00")), "2025-12-31-18")

    @patch("src.collection.time.sleep")
    def test_retries(self, sleep):
        def err(code):
            return HTTPError("https://example.org", code, "помилка", {}, None)
        self.assertEqual(retry(Mock(side_effect=[err(429), err(503), 5]))(), 5)
        self.assertEqual(sleep.call_count, 2)
        with self.assertRaises(HTTPError):
            retry(Mock(side_effect=err(403)))()
        self.assertEqual(sleep.call_count, 2)

    def test_changes(self):
        diff = m.changes({"a":"1.0","b":"1","c":"2"}, {"a":"1","b":"2","d":"3"})
        self.assertEqual([i["kind"] for i in diff], ["перегляд", "відсутній", "новий"])
        self.assertEqual(diff[0]["before"], "1")

    def test_coverage(self):
        values = {"/pipe/2025-01":"1", "/pipe/2025-03":"2"}
        self.assertEqual(m.coverage(values,date(2026,1,1))["/pipe"]["missing"], 9)
        with self.assertRaises(ValueError):
            m.validate("pipe", values, "2025-03")
        with self.assertRaises(ValueError):
            m.validate("pipe", {"/pipe/2025-01":"1"}, "2024-12")

    def test_census(self):
        page = (b"Russia millions of U.S. dollars <tr><th>Month</th><th>Exports</th>"
                b"<th>Imports</th><th>Balance</th></tr><tr><td>January 2025</td>"
                b"<td>2</td><td>3</td><td>-1</td></tr>")
        self.assertEqual(m.census(page), {"US/TO_RU/2025-01":"2000000","US/FROM_RU/2025-01":"3000000"})
        for target in (b"Exports", b"-1", b"Russia", b"millions"):
            with self.assertRaises(ValueError):
                m.census(page.replace(target, b"0"))

    def test_entsog(self):
        rows = [dict(pointKey="ITP-00549", directionKey="entry", operatorKey="BG-TSO-0001",
                     indicator="Physical Flow", periodType="day", unit="kWh/d", value=1,
                     periodFrom=f"2025-01-{n:02}") for n in range(1, 32)]
        def result(entries):
            return m.pipeline(json.dumps({"operationalData":entries}))
        self.assertEqual(result(rows), {"BG/ITP00549_KWH/2025-01":"31"})
        self.assertEqual(result(rows[:-1]), {})
        with self.assertRaises(ValueError):
            result(rows+rows)
        with self.assertRaises(ValueError):
            result([dict(rows[0], unit="m3")])

    def test_india_duplicate(self):
        with self.assertRaises(ValueError):
            m.extract("india", b"month,flow,country,value_inr,value_usd\n" +
                      b"2025-01,exports,RUSSIA,,1\n"*2, "2025-01")

    def test_country_and_flow(self):
        values = {"US/TO_RU/2025-01": "1", "US/FROM_RU/2025-01": "2"}
        m.validate("us", values, "2025-01")
        for key, rows in (("india", values), ("lng", {"/pipe/2025-01":"1"}),
                          ("us", {"US/TO_RU/2025-01":"1", "US/EXPORT/2025-01":"2"})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.validate(key, rows, "2025-01")

    def test_lost_tail(self):
        full = {"/lng/2025-01":"1", "/lng/2025-02":"2"}
        short = {"/lng/2025-01":"1"}
        m.validate("lng", short, "2025-02")
        for group in ("comparison", "revisions"):
            with self.assertRaisesRegex(ValueError, "2025-02"):
                m.check_history({group: m.changes(full, short)})
        m.check_history({"comparison": m.changes(short, full)})
