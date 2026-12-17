import csv
import json
import tempfile
import unittest
from pathlib import Path

from auto_ingest import IngestionError, ingest_candidate


class TestAutoIngest(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.table = self.root / "table1.csv"
        self.output = self.root / "isolated-table1.csv"
        self.lineage = self.root / "lineage.csv"
        fieldnames = [
            "code", "indicator", "geography", "unit", "frequency",
            "status", "expected", "filled", "filled_pct", "confirmed",
            "2025-01", "2025-02",
        ]
        with self.table.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerow({
                "code": "TEST_IND",
                "indicator": "Test indicator",
                "geography": "Partner",
                "unit": "index",
                "frequency": "M",
                "status": "no_admitted_observation",
                "expected": "2",
                "filled": "0",
                "filled_pct": "0",
                "confirmed": "0",
                "2025-01": "",
                "2025-02": "",
            })
        with self.lineage.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["code", "period", "value"], lineterminator="\n")
            writer.writeheader()

    def tearDown(self):
        self.tempdir.cleanup()

    def payload(self, **overrides):
        record = {
            "code": "TEST_IND",
            "period": "2025-02",
            "value": 101.25,
            "unit": "index",
            "frequency": "M",
            "source_url": "https://independent.example.org/data.csv",
            "observed_date": "2025-03-05",
            "citation": "Independent monthly dataset, table 2",
        }
        record.update(overrides)
        return json.dumps([record]).encode("utf-8")

    def test_missing_source_is_blocked(self):
        with self.assertRaises(IngestionError) as context:
            ingest_candidate(
                "", "TEST_IND", "2025-02", self.table, self.output,
                lineage_path=self.lineage, fetcher=lambda url: b"",
            )
        self.assertIn("blocked", str(context.exception).lower())
        self.assertFalse(self.output.exists())

    def test_duplicate_payload_is_blocked(self):
        record = json.loads(self.payload())
        duplicate = json.dumps([record, record]).encode("utf-8")
        with self.assertRaises(IngestionError):
            ingest_candidate(
                "https://independent.example.org/data.json",
                "TEST_IND", "2025-02", self.table, self.output,
                lineage_path=self.lineage, fetcher=lambda url: duplicate,
            )
        self.assertFalse(self.output.exists())

    def test_wrong_frequency_is_blocked(self):
        with self.assertRaises(IngestionError):
            ingest_candidate(
                "https://independent.example.org/data.json",
                "TEST_IND", "2025-02", self.table, self.output,
                lineage_path=self.lineage,
                fetcher=lambda url: self.payload(frequency="Q"),
            )
        self.assertFalse(self.output.exists())

    def test_wrong_unit_is_blocked(self):
        with self.assertRaises(IngestionError):
            ingest_candidate(
                "https://independent.example.org/data.json",
                "TEST_IND", "2025-02", self.table, self.output,
                lineage_path=self.lineage,
                fetcher=lambda url: self.payload(unit="percent"),
            )
        self.assertFalse(self.output.exists())

    def test_existing_value_is_not_overwritten(self):
        with self.table.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
            fieldnames = list(rows[0].keys())
        rows[0]["2025-02"] = "99"
        with self.table.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

        with self.assertRaises(IngestionError) as context:
            ingest_candidate(
                "https://independent.example.org/data.json",
                "TEST_IND", "2025-02", self.table, self.output,
                lineage_path=self.lineage, fetcher=lambda url: self.payload(),
            )
        self.assertIn("overwrite", str(context.exception))
        self.assertFalse(self.output.exists())

    def test_duplicate_lineage_is_blocked(self):
        with self.lineage.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["code", "period", "value"], lineterminator="\n")
            writer.writerow({"code": "TEST_IND", "period": "2025-02", "value": "100"})
        with self.assertRaises(IngestionError):
            ingest_candidate(
                "https://independent.example.org/data.json",
                "TEST_IND", "2025-02", self.table, self.output,
                lineage_path=self.lineage, fetcher=lambda url: self.payload(),
            )
        self.assertFalse(self.output.exists())

    def test_writes_only_isolated_copy(self):
        before = self.table.read_bytes()
        result = ingest_candidate(
            "https://independent.example.org/data.json",
            "TEST_IND", "2025-02", self.table, self.output,
            lineage_path=self.lineage, fetcher=lambda url: self.payload(),
        )
        self.assertEqual(before, self.table.read_bytes())
        self.assertEqual(result["value"], 101.25)

        with self.output.open("r", encoding="utf-8", newline="") as handle:
            row = next(csv.DictReader(handle))
        self.assertEqual(row["2025-02"], "101.25")
        self.assertEqual(row["filled"], "1")
        self.assertEqual(row["filled_pct"], "50.0")


if __name__ == "__main__":
    unittest.main()
