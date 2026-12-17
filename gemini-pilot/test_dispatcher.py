import csv
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

from auto_ingest import IngestionError
from dispatcher import CandidateRequest, MAX_RETRIES, dispatch


class FakeAdapter:
    def __init__(self, requests, payload, failures=0):
        self.requests = requests
        self.payload = payload
        self.failures = failures
        self.fetch_calls = 0

    def candidates(self):
        return iter(self.requests)

    def fetch(self, url):
        self.fetch_calls += 1
        if self.fetch_calls <= self.failures:
            raise urllib.error.URLError("temporary network failure")
        return self.payload


class TestDispatcher(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.table = self.root / "table1.csv"
        self.output_dir = self.root / "output"
        self.lineage = self.root / "lineage.csv"
        self.evidence = self.root / "evidence"
        self.artifact = self.root / "handoff" / "dispatch.json"
        fieldnames = ["code", "unit", "frequency", "2025-02"]
        with self.table.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerow(
                {"code": "TEST_IND", "unit": "index", "frequency": "M", "2025-02": ""}
            )
        self.lineage.write_text("code,period,value\n", encoding="utf-8")
        self.payload = json.dumps(
            [
                {
                    "code": "TEST_IND",
                    "period": "2025-02",
                    "value": "101.25",
                    "unit": "index",
                    "frequency": "M",
                    "source_url": "https://data.oecd.org/series/test",
                    "observed_date": "2025-03-05",
                    "citation": "OECD monthly dataset, table 2",
                }
            ]
        ).encode("utf-8")
        self.request = CandidateRequest(
            "https://data.oecd.org/series/test.json", "TEST_IND", "2025-02"
        )

    def tearDown(self):
        self.tempdir.cleanup()

    def run_dispatch(self, adapter, **overrides):
        options = {
            "table_path": self.table,
            "output_dir": self.output_dir,
            "artifact_path": self.artifact,
            "lineage_path": self.lineage,
            "evidence_dir": self.evidence,
            "sleep": lambda seconds: None,
        }
        options.update(overrides)
        return dispatch(adapter, **options)

    def test_deduplicates_cell_and_hands_off_success_artifact(self):
        adapter = FakeAdapter([self.request, self.request], self.payload, failures=1)
        report = self.run_dispatch(adapter)

        self.assertEqual(report["status"], "completed")
        self.assertEqual(
            [entry["status"] for entry in report["entries"]],
            ["ingested", "duplicate"],
        )
        self.assertEqual(adapter.fetch_calls, 2)
        artifact = json.loads(self.artifact.read_text(encoding="utf-8"))
        self.assertEqual(artifact, report)
        self.assertEqual(report["entries"][0]["result"]["value"], "101.25")
        self.assertEqual(len(list(self.output_dir.glob("*.csv"))), 1)

    def test_retries_are_bounded_and_failures_are_handed_off(self):
        adapter = FakeAdapter([self.request], self.payload, failures=MAX_RETRIES + 1)
        report = self.run_dispatch(adapter, max_retries=MAX_RETRIES)

        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["entries"][0]["status"], "blocked")
        self.assertEqual(adapter.fetch_calls, MAX_RETRIES + 1)
        self.assertTrue(self.artifact.exists())
        self.assertFalse(self.output_dir.exists())

    def test_retry_limit_cannot_be_configured_above_hard_bound(self):
        with self.assertRaisesRegex(ValueError, "between 0 and"):
            self.run_dispatch(FakeAdapter([], self.payload), max_retries=MAX_RETRIES + 1)
        self.assertFalse(self.artifact.exists())

    def test_existing_artifact_is_not_overwritten(self):
        self.artifact.parent.mkdir(parents=True)
        self.artifact.write_text("preserve\n", encoding="utf-8")
        with self.assertRaisesRegex(IngestionError, "existing artifact"):
            self.run_dispatch(FakeAdapter([], self.payload))
        self.assertEqual(self.artifact.read_text(encoding="utf-8"), "preserve\n")


if __name__ == "__main__":
    unittest.main()
