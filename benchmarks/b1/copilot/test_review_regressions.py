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

    def test_invalid_dates_do_not_block_later_valid_records(self):
        bad = "GDP,2023-02,1,https://example.com,2023-02-29"
        good = "CPI,2024-02,2,https://example.com,2024-02-29"
        result = validate_evidence_csv(HEADER + "\n" + bad + "\n" + good)
        self.assertEqual(result["summary"], {"accepted": 1, "rejected": 1, "duplicates": 0})
        self.assertEqual(result["accepted"][0]["indicator"], "CPI")

    def test_same_key_different_value_is_duplicate(self):
        first = "GDP,2024-02,1,https://example.com,2024-02-29"
        second = "GDP,2024-02,99,https://example.com,2024-03-01"
        result = validate_evidence_csv(HEADER + "\n" + first + "\n" + second)
        self.assertEqual(result["accepted"][0]["value"], "1")
        self.assertEqual(result["rejected"], [{"row": 2, "reason": "duplicate"}])

    def test_invalid_url_control_character_is_rejected(self):
        row = 'GDP,2024-02,1,"https://example.com/evil\tpath",2024-02-29'
        result = validate_evidence_csv(HEADER + "\n" + row)
        self.assertEqual(result["rejected"][0]["reason"], "invalid_url")

if __name__ == "__main__":
    unittest.main()
