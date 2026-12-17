import unittest
from first_cell import validate_candidate_row

class TestFirstCellValidator(unittest.TestCase):
    
    def test_valid_row(self):
        valid_row = {
            "indicator": "GDP_GROWTH",
            "period": "2024",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://www.statista.com/statistics/sample",
            "observed_date": "2024-06-15",
            "citation": "Official Federal Statistics Bulletin 2024, table 3.1"
        }
        is_valid, err = validate_candidate_row(valid_row)
        self.assertTrue(is_valid, f"Expected valid row, got error: {err}")
        self.assertIsNone(err)

    def test_missing_field(self):
        row = {
            "indicator": "GDP_GROWTH",
            "period": "2024",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://www.statista.com/statistics/sample",
            "observed_date": "2024-06-15"
            # missing citation
        }
        is_valid, err = validate_candidate_row(row)
        self.assertFalse(is_valid)
        self.assertIn("Missing required field", err)

    def test_empty_field(self):
        row = {
            "indicator": "",
            "period": "2024",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://www.statista.com/statistics/sample",
            "observed_date": "2024-06-15",
            "citation": "Official Federal Statistics Bulletin 2024"
        }
        is_valid, err = validate_candidate_row(row)
        self.assertFalse(is_valid)
        self.assertIn("cannot be empty", err)

    def test_invalid_period(self):
        row = {
            "indicator": "GDP_GROWTH",
            "period": "INVALID",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://www.statista.com/statistics/sample",
            "observed_date": "2024-06-15",
            "citation": "Official Federal Statistics Bulletin 2024"
        }
        is_valid, err = validate_candidate_row(row)
        self.assertFalse(is_valid)
        self.assertIn("Invalid period format", err)

    def test_invalid_numeric_value(self):
        row = {
            "indicator": "GDP_GROWTH",
            "period": "2024",
            "value": "not-a-number",
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://www.statista.com/statistics/sample",
            "observed_date": "2024-06-15",
            "citation": "Official Federal Statistics Bulletin 2024"
        }
        is_valid, err = validate_candidate_row(row)
        self.assertFalse(is_valid)
        self.assertIn("Invalid numeric value", err)

    def test_non_https_url(self):
        row = {
            "indicator": "GDP_GROWTH",
            "period": "2024",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "http://www.statista.com/statistics/sample",
            "observed_date": "2024-06-15",
            "citation": "Official Federal Statistics Bulletin 2024"
        }
        is_valid, err = validate_candidate_row(row)
        self.assertFalse(is_valid)
        self.assertIn("Source URL must start with 'https://'", err)

    def test_suspicious_domain(self):
        row = {
            "indicator": "GDP_GROWTH",
            "period": "2024",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://example.com/data",
            "observed_date": "2024-06-15",
            "citation": "Official Federal Statistics Bulletin 2024"
        }
        is_valid, err = validate_candidate_row(row)
        self.assertFalse(is_valid)
        self.assertIn("Suspicious or test domain detected", err)

    def test_invalid_date_format(self):
        row = {
            "indicator": "GDP_GROWTH",
            "period": "2024",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://www.statista.com/statistics/sample",
            "observed_date": "15-06-2024",
            "citation": "Official Federal Statistics Bulletin 2024"
        }
        is_valid, err = validate_candidate_row(row)
        self.assertFalse(is_valid)
        self.assertIn("Observed date must be in YYYY-MM-DD format", err)

    def test_fabricated_citation(self):
        row = {
            "indicator": "GDP_GROWTH",
            "period": "2024",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://www.statista.com/statistics/sample",
            "observed_date": "2024-06-15",
            "citation": "unknown"
        }
        is_valid, err = validate_candidate_row(row)
        self.assertFalse(is_valid)
        self.assertIn("Invalid or fabricated citation provenance", err)

    def test_brief_citation(self):
        row = {
            "indicator": "GDP_GROWTH",
            "period": "2024",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://www.statista.com/statistics/sample",
            "observed_date": "2024-06-15",
            "citation": "short"
        }
        is_valid, err = validate_candidate_row(row)
        self.assertFalse(is_valid)
        self.assertIn("Citation is too brief", err)

if __name__ == "__main__":
    unittest.main()
