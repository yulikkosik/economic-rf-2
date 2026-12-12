"""Тести перевірки походження даних."""
import tempfile
import unittest
from pathlib import Path
from src.provenance_audit import audit_file


class ProvenanceAuditTests(unittest.TestCase):
    def write_csv(self, content):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / "sample.csv"
        path.write_text(content, encoding="utf-8")
        return path

    def test_valid_metadata_is_not_independent_verification(self):
        header = "series,period,value,unit,source,origin,url,methodology,sha256,confidence,status\n"
        row = "lng,2025-01,12,млн м³,Bruegel,Bloomberg,https://example.org/source.csv,сума добових значень," + "a" * 64 + ",середній,потребує перевірки\n"
        result = audit_file(self.write_csv(header + row))
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["rows"], 1)
        self.assertFalse(result["independently_verified"])

    def test_duplicate_and_missing_provenance(self):
        header = "series,period,value,unit,source,origin,url,methodology,sha256,confidence,status\n"
        row = "lng,2025-01,12,млн м³,Bruegel,Bloomberg,http://example.org/source.csv,сума," + "a" * 64 + ",середній,потребує перевірки\n"
        result = audit_file(self.write_csv(header + row + row))
        self.assertTrue(any("повтор місяця" in item for item in result["issues"]))
        self.assertTrue(any("HTTPS" in item for item in result["issues"]))

    def test_missing_columns(self):
        result = audit_file(self.write_csv("series,period,value\nlng,2025-01,1\n"))
        self.assertTrue(any("Відсутні стовпці" in item for item in result["issues"]))


if __name__ == "__main__":
    unittest.main()
