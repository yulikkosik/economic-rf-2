"""Independent regression checks following Gemini CLI review of Copilot PR #54.

These tests intentionally do not alter the implementation under review.
"""
import unittest
from evidence_validator import validate_evidence_csv

HEADER = "indicator,period,value,source_url,observed_at"

class IndependentReviewRegressions(unittest.TestCase):
    def test_out_of_range_url_port_rejected_without_exception(self):
        row = "GDP,2024-02,1,https://example.com:99999/path,2024-02-29"
        result = validate_evidence_csv(HEADER + "\n" + row)
        self.assertEqual(result["rejected"], [{"row": 1, "reason": "invalid_url"}])

    def test_non_numeric_port_rejected_without_exception(self):
        row = "GDP,2024-02,1,https://example.com:notaport/path,2024-02-29"
        result = validate_evidence_csv(HEADER + "\n" + row)
        self.assertEqual(result["rejected"], [{"row": 1, "reason": "invalid_url"}])

    def test_malformed_unterminated_quote_is_reported(self):
        row = 'GDP,2024-02,1,https://example.com,2024-02-29,"unterminated'
        result = validate_evidence_csv(HEADER + "\n" + row)
        self.assertEqual(result["summary"], {"accepted": 0, "rejected": 1, "duplicates": 0})
        self.assertEqual(result["rejected"], [{"row": 1, "reason": "invalid_value"}])

    def test_valid_record_before_unterminated_quote_is_retained(self):
        good = "GDP,2024-02,1,https://example.com,2024-02-29"
        bad = 'CPI,2024-03,2,https://example.com,2024-03-31,"unterminated'
        result = validate_evidence_csv(HEADER + "\n" + good + "\n" + bad)
        self.assertEqual(result["summary"], {"accepted": 1, "rejected": 1, "duplicates": 0})
        self.assertEqual(result["accepted"][0]["indicator"], "GDP")

    def test_valid_row_after_semantic_error_is_processed(self):
        invalid = "1GDP,2024-02,1,https://example.com,2024-02-29"
        valid = "CPI,2024-03,2,https://example.com,2024-03-31"
        result = validate_evidence_csv(HEADER + "\n" + invalid + "\n" + valid)
        self.assertEqual(result["summary"], {"accepted": 1, "rejected": 1, "duplicates": 0})
        self.assertEqual(result["accepted"][0]["indicator"], "CPI")

    def test_empty_data_rows_are_not_invented(self):
        result = validate_evidence_csv(HEADER + "\n")
        self.assertEqual(result["summary"], {"accepted": 0, "rejected": 0, "duplicates": 0})

if __name__ == "__main__":
    unittest.main()
