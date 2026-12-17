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
        self.output = self.root / "output" / "table1.csv"
        self.lineage = self.root / "lineage.csv"
        self.evidence = self.root / "evidence"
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
            "value": "101.25",
            "unit": "index",
            "frequency": "M",
            "source_url": "https://data.oecd.org/series/test",
            "observed_date": "2025-03-05",
            "citation": "OECD monthly dataset, table 2",
        }
        record.update(overrides)
        return json.dumps([record]).encode("utf-8")

    def ingest(
        self,
        payload=None,
        period="2025-02",
        candidate_url="https://data.oecd.org/series/test.json",
        output=None,
    ):
        return ingest_candidate(
            candidate_url,
            "TEST_IND",
            period,
            self.table,
            self.output if output is None else output,
            lineage_path=self.lineage,
            fetcher=lambda url: self.payload() if payload is None else payload,
            evidence_dir=self.evidence,
        )

    def test_missing_source_is_blocked_without_writes(self):
        with self.assertRaises(IngestionError):
            ingest_candidate(
                "", "TEST_IND", "2025-02", self.table, self.output,
                lineage_path=self.lineage, fetcher=lambda url: b"",
                evidence_dir=self.evidence,
            )
        self.assertFalse(self.output.exists())
        self.assertFalse(self.evidence.exists())

    def test_duplicate_candidate_is_blocked(self):
        record = json.loads(self.payload())[0]
        duplicate = json.dumps([record, record]).encode("utf-8")
        with self.assertRaisesRegex(IngestionError, "duplicate records"):
            self.ingest(duplicate)
        self.assertFalse(self.output.exists())

    def test_wrong_frequency_and_period_are_blocked(self):
        with self.assertRaisesRegex(IngestionError, "does not match frequency"):
            self.ingest(self.payload(frequency="Q"))
        with self.assertRaisesRegex(IngestionError, "Invalid period format"):
            self.ingest(self.payload(period="2025-13"), period="2025-13")
        self.assertFalse(self.output.exists())

    def test_wrong_unit_is_blocked(self):
        with self.assertRaisesRegex(IngestionError, "unit does not match"):
            self.ingest(self.payload(unit="percent"))
        self.assertFalse(self.output.exists())

    def test_existing_value_or_lineage_is_not_overwritten(self):
        before = self.table.read_bytes()
        with self.table.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
            fieldnames = list(rows[0].keys())
        rows[0]["2025-02"] = "99"
        with self.table.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        with self.assertRaisesRegex(IngestionError, "overwrite"):
            self.ingest()
        self.assertFalse(self.output.exists())

        self.table.write_bytes(before)
        with self.lineage.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["code", "period", "value"], lineterminator="\n")
            writer.writerow({"code": "TEST_IND", "period": "2025-02", "value": ""})
        with self.assertRaisesRegex(IngestionError, "duplicate lineage"):
            self.ingest()
        self.assertFalse(self.output.exists())

    def test_existing_output_is_never_replaced(self):
        self.output.parent.mkdir(parents=True)
        self.output.write_text("keep this file\n", encoding="utf-8")
        before = self.output.read_bytes()
        with self.assertRaisesRegex(IngestionError, "existing output"):
            self.ingest()
        self.assertEqual(self.output.read_bytes(), before)

    def test_malformed_table_schema_is_blocked(self):
        self.table.write_text(
            "code,unit,frequency,2025-02\nTEST_IND,index,M\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(IngestionError, "inconsistent number of columns"):
            self.ingest()
        self.assertFalse(self.output.exists())

    def test_existing_archive_cannot_be_reused_with_different_source_url(self):
        self.ingest()
        second_output = self.root / "output" / "second-table1.csv"
        with self.assertRaisesRegex(IngestionError, "conflicting provenance"):
            self.ingest(
                candidate_url="https://mirror.example.net/series/test.json",
                output=second_output,
            )
        self.assertFalse(second_output.exists())

    def test_writes_one_isolated_cell_and_archives_source(self):
        before = self.table.read_bytes()
        result = self.ingest()
        self.assertEqual(self.table.read_bytes(), before)
        self.assertEqual(result["value"], "101.25")

        with self.output.open("r", encoding="utf-8", newline="") as handle:
            row = next(csv.DictReader(handle))
        self.assertEqual(row["2025-02"], "101.25")
        self.assertEqual(row["filled"], "1")
        self.assertEqual(row["filled_pct"], "50.0")
        self.assertEqual(row["confirmed"], "0")

        archived = Path(result["source_archive"])
        manifest = json.loads(Path(result["evidence_manifest"]).read_text(encoding="utf-8"))
        self.assertEqual(archived.read_bytes(), self.payload())
        self.assertEqual(manifest["candidate_url"], "https://data.oecd.org/series/test.json")
        self.assertEqual(manifest["sha256"], result["source_sha256"])
        self.assertEqual(manifest["independent_review"], "not_performed")
        self.assertFalse(manifest["admitted"])
        self.assertFalse(result["admitted"])
        self.assertTrue(manifest["retrieved_at"])


if __name__ == "__main__":
    unittest.main()
