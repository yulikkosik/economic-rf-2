"""Offline tests using a minimal reconstruction from the reviewed 2002 extract."""
import json
import unittest
from unittest.mock import patch

from scripts import steel_quarter as steel


class SteelQuarter(unittest.TestCase):
    def setUp(self):
        self.e = json.loads(steel.EVIDENCE.read_bytes())
        self.series = dict(periods=list(self.e["months"]), crude=list(self.e["months"].values()),
                           source=[self.e["source"]] * 12, revised=[True] * 12)
        self.db = dict(meta=dict(units=self.e["units"], generated_at=self.e["generated_at"]),
                       iso3={"Russia": "RUS"}, countries=["Russia"],
                       monthly={"Russia": self.series},
                       annual={"Russia": {"2002": self.e["monthly_series_total"]}})

    def raw(self):
        return ("// dashboard\nconst STEEL_DB = " + json.dumps(self.db) + ";\n").encode()

    def test_extract_single_vintage(self):
        result = steel.extract(self.raw(), 2002)
        self.assertEqual(steel.quarter(result, "2002-Q4"),
                         {"2002-10": 5038, "2002-11": 4826, "2002-12": 5050})
        self.assertEqual(steel.reviewed()["value"], 14914)
        self.assertFalse(steel.reviewed()["confirmed"])

    def test_incomplete_year(self):
        for column in self.series.values():
            column.pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            steel.extract(self.raw(), 2002)

    def test_duplicate_month(self):
        self.series["periods"][-1] = "2002-11"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            steel.extract(self.raw(), 2002)

    def test_reject_other_country_or_units(self):
        self.db["iso3"]["Russia"] = "CIS"
        with self.assertRaisesRegex(ValueError, "territory"):
            steel.extract(self.raw(), 2002)
        self.db["iso3"]["Russia"] = "RUS"
        self.db["meta"]["units"] = "Mt"
        with self.assertRaisesRegex(ValueError, "units"):
            steel.extract(self.raw(), 2002)

    def test_no_mixed_feeds_or_revisions(self):
        for column, value in [("source", "other"), ("revised", False)]:
            old = self.series[column][-1]
            self.series[column][-1] = value
            with self.assertRaises(ValueError):
                steel.extract(self.raw(), 2002)
            self.series[column][-1] = old

    def test_missing_invalid_or_zero(self):
        for v in (None, False, 0, -1, "NaN"):
            self.series["crude"][-1] = v
            with self.assertRaisesRegex(ValueError, "undocumented"):
                steel.extract(self.raw(), 2002)

    def test_total_mismatch(self):
        self.db["annual"]["Russia"]["2002"] += 1
        with self.assertRaisesRegex(ValueError, "total mismatch"):
            steel.extract(self.raw(), 2002)

    def test_no_executable_content_or_duplicate_keys(self):
        for raw in (b"<html>blocked</html>", self.raw() + b"alert(1)",
                    b'const STEEL_DB = {"x":1,"x":2};'):
            with self.assertRaises(ValueError):
                steel.extract(raw, 2002)

    def test_changed_snapshot_blocks_replay_from_web(self):
        with patch.object(steel, "collect", return_value=dict(self.e, sha256="changed")):
            with self.assertRaisesRegex(ValueError, "source changed"):
                steel.reviewed(online=True)

    def test_empty_fill_and_no_overwrite(self):
        rows = steel.read_table()
        row = next(r for r in rows if r["code"] == "STEEL")
        receipt = steel.reviewed()
        row[steel.TARGET] = ""
        self.assertTrue(steel.check_target(rows, receipt))
        row[steel.TARGET] = str(receipt["value"])
        self.assertFalse(steel.check_target(rows, receipt))
        row[steel.TARGET] = "1"
        with self.assertRaisesRegex(ValueError, "overwrite"):
            steel.check_target(rows, receipt)

    def test_scan_skips_filled_and_holds_new_snapshot(self):
        rows = [{"code": "STEEL", "1991-Q1": "", "2002-Q3": "filled", "2002-Q4": ""}]
        with patch.object(steel, "download", return_value=(b"sample", self.raw())):
            blocked, candidate = steel.scan(rows)
        self.assertEqual(blocked["periods"], ["1991-Q1"])
        self.assertEqual(candidate["candidate_kt"], 14914)
        self.assertFalse(candidate["reviewed"])

    def test_no_network_when_complete(self):
        with patch.object(steel, "download", side_effect=AssertionError):
            self.assertEqual(steel.scan([{"code": "STEEL", "2002-Q4": "filled"}]), [])
