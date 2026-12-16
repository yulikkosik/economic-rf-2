import csv
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.admission.system import AdmissionError, _eligible_periods, admit


class AdmissionSystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "reports/block0051").mkdir(parents=True)
        (self.root / "data").mkdir()
        self._write_fixture()
        subprocess.run(["git", "init", "-q", "-b", "admission-test", str(self.root)], check=True)
        self.head = hashlib.sha1(b"fixture-head").hexdigest()
        self.candidate = self._candidate()

    def tearDown(self):
        self.temp.cleanup()

    def _write_fixture(self):
        periods = ["2022-10", "2022-11"]
        header = ["code", "indicator", "geography", "unit", "frequency", "status",
                  "expected", "filled", "filled_pct", "confirmed", *periods]
        row = ["SANCTION_ADD", "Нові санкційні обмеження ЄС", "РФ", "од.", "M",
               "verified_eu_legal_first_listings", "2", "1", "50.000000", "0", "41", ""]
        with (self.root / "reports/block0051/table1.csv").open("w", encoding="utf-8",
                                                                  newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(header)
            writer.writerow(row)
        (self.root / "reports/block0051/summary.json").write_text(json.dumps({
            "catalog_cells": 1, "catalog_expected": 2, "catalog_nonempty": 1,
            "confirmed_cells": 0,
        }), encoding="utf-8")
        with (self.root / "reports/block0051/gaps.csv").open("w", encoding="utf-8",
                                                                newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["code", "layer", "geography", "frequency", "expected",
                             "filled", "missing", "status", "missing_periods",
                             "source_or_candidate"])
            writer.writerow(["SANCTION_ADD", "catalog", "РФ", "M", "2", "1", "1",
                             "verified_eu_legal_first_listings", "2022-11", ""])
        with (self.root / "reports/block0051/lineage.csv").open(
                "w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["code", "period", "value", "unit", "source", "status",
                             "snapshot_date", "vintage_warning"])
            writer.writerow(["SANCTION_ADD", "2022-10", "41", "од.", "https://one.example",
                             "verified_eu_legal_first_listings", "2026-12-16", ""])
        (self.root / "data/catalog.csv").write_text(
            "code|meaning|unit|frequency|geography\n"
            "SANCTION_ADD|Кількість перших внесень до Annex I|од.|M|РФ\n",
            encoding="utf-8",
        )

    def _candidate(self):
        sources = []
        for i, host in enumerate(("source-a.example", "source-b.example"), 1):
            archive = f"data/evidence/source-{i}.txt"
            body = f"Primary source {i}: reviewed complete monthly record.".encode()
            target = self.root / archive
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
            sources.append({
                "url": f"https://{host}/legal-record",
                "archive_path": archive,
                "sha256": hashlib.sha256(body).hexdigest(),
                "independent_group": f"publisher-{i}",
                "primary": True,
                "covers_period": True,
                "period": "2022-11",
                "value": 7,
                "unit": "од.",
                "geography": "РФ",
                "definition": "Кількість перших внесень до Annex I",
                "role": "replication",
            })
        return {
            "id": "test-admission-2022-11",
            "code": "SANCTION_ADD",
            "period": "2022-11",
            "value": 7,
            "unit": "од.",
            "geography": "РФ",
            "frequency": "M",
            "definition": "Кількість перших внесень до Annex I",
            "method": "Пораховано перші внесення у первинних актах за місяць.",
            "status": "verified_eu_legal_first_listings",
            "review_status": "approved_research_only",
            "reviewer": "Independent reviewer",
            "reviewed_at": "2026-12-16",
            "source_independence_checked": True,
            "definition_match_checked": True,
            "period_complete": True,
            "sources": sources,
        }

    def _admit(self, candidate=None, expected_head=None, branch="admission-test"):
        def fake_git(_root, *args):
            if args == ("rev-parse", "--git-path", "admission-system.lock"):
                return ".git/admission-system.lock"
            if args == ("branch", "--show-current"):
                return branch
            if args == ("rev-parse", "HEAD"):
                return self.head
            raise AssertionError(f"Unexpected git command: {args}")

        with mock.patch("tools.admission.system._git", side_effect=fake_git):
            return admit(self.root, candidate or self.candidate, expected_head or self.head)

    def test_admission_adds_one_cell_and_preserves_confirmed_count(self):
        result = self._admit()
        self.assertEqual(result["delta"], 1)
        with (self.root / "reports/block0051/table1.csv").open(
                encoding="utf-8", newline="") as stream:
            row = next(csv.DictReader(stream))
        self.assertEqual(row["2022-11"], "7")
        self.assertEqual(row["2022-10"], "41")
        self.assertEqual(row["filled"], "2")
        self.assertEqual(row["confirmed"], "0")
        summary = json.loads((self.root / "reports/block0051/summary.json").read_text())
        self.assertEqual(summary["catalog_cells"], 2)
        with (self.root / "reports/block0051/gaps.csv").open(
                encoding="utf-8", newline="") as stream:
            gap = next(csv.DictReader(stream))
        self.assertEqual(gap["missing_periods"], "")
        self.assertEqual((gap["filled"], gap["missing"]), ("2", "0"))
        with (self.root / "reports/block0051/lineage.csv").open(
                encoding="utf-8", newline="") as stream:
            lineage = list(csv.DictReader(stream))
        self.assertEqual(len(lineage), 2)
        self.assertIn("https://source-a.example/legal-record", lineage[-1]["source"])
        self.assertTrue((self.root / "reports/block0051/passports/"
                         "test-admission-2022-11.json").is_file())

    def test_gap_calendar_respects_frequency(self):
        periods = ["1991-Q1", "1991-Q2", "2022-01", "2022-03", "2022-06"]
        self.assertEqual(_eligible_periods("Q", periods),
                         ["1991-Q1", "1991-Q2", "2022-03", "2022-06"])
        self.assertEqual(_eligible_periods("Y", periods), [])

    def test_repeat_is_idempotent_with_zero_delta(self):
        self._admit()
        result = self._admit()
        self.assertEqual(result["status"], "already_admitted")
        self.assertEqual(result["delta"], 0)

    def test_manual_october_example_cannot_be_admitted_twice(self):
        duplicate = {"id": "manual-example-duplicate", "code": "SANCTION_ADD",
                     "period": "2022-10", "value": 41}
        before = (self.root / "reports/block0051/table1.csv").read_bytes()
        with self.assertRaisesRegex(AdmissionError, "вже заповнена"):
            self._admit(candidate=duplicate)
        self.assertEqual((self.root / "reports/block0051/table1.csv").read_bytes(), before)

    def test_incomplete_source_is_rejected(self):
        self.candidate["sources"][0]["covers_period"] = False
        with self.assertRaisesRegex(AdmissionError, "повним первинним джерелом"):
            self._admit()

    def test_zero_without_complete_month_evidence_is_rejected(self):
        self.candidate["value"] = 0
        self.candidate["complete_month_reviewed"] = True
        with self.assertRaisesRegex(AdmissionError, "Нуль без доказу повноти"):
            self._admit()

    def test_sources_from_same_independent_group_are_rejected(self):
        self.candidate["sources"][1]["independent_group"] = (
            self.candidate["sources"][0]["independent_group"]
        )
        with self.assertRaisesRegex(AdmissionError, "однієї групи"):
            self._admit()

    def test_conflicting_primary_values_are_rejected(self):
        self.candidate["sources"][1]["value"] = 8
        with self.assertRaisesRegex(AdmissionError, "суперечать допущеному значенню"):
            self._admit()

    def test_definition_mismatch_is_rejected(self):
        self.candidate["definition"] = "Інше визначення"
        with self.assertRaisesRegex(AdmissionError, "Визначення не збігається"):
            self._admit()

    def test_corrupted_summary_is_rejected_without_table_change(self):
        path = self.root / "reports/block0051/summary.json"
        summary = json.loads(path.read_text())
        summary["catalog_cells"] = 99
        path.write_text(json.dumps(summary), encoding="utf-8")
        before = (self.root / "reports/block0051/table1.csv").read_bytes()
        with self.assertRaisesRegex(AdmissionError, "Зіпсоване зведення"):
            self._admit()
        self.assertEqual((self.root / "reports/block0051/table1.csv").read_bytes(), before)

    def test_git_head_conflict_is_rejected(self):
        with self.assertRaisesRegex(AdmissionError, "Конфлікт Git"):
            self._admit(expected_head="0" * 40)

    def test_main_branch_is_never_modified(self):
        with self.assertRaisesRegex(AdmissionError, "main заборонені"):
            self._admit(branch="main")
        self.assertFalse((self.root / "reports/block0051/admission_journal.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
