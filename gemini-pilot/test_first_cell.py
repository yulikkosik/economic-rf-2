import unittest

from first_cell import validate_candidate_row


class TestFirstCellValidator(unittest.TestCase):
    def setUp(self):
        self.row = {
            "indicator": "GDP_GROWTH",
            "period": "2024-Q1",
            "value": 3.5,
            "unit": "%",
            "frequency": "Q",
            "source_url": "https://data.oecd.org/example",
            "observed_date": "2024-06-15",
            "citation": "OECD quarterly dataset, table 3.1",
        }

    def test_valid_row(self):
        self.assertEqual(validate_candidate_row(self.row), (True, None))

    def test_requires_unit_and_frequency(self):
        for field in ("unit", "frequency"):
            with self.subTest(field=field):
                row = dict(self.row)
                del row[field]
                valid, error = validate_candidate_row(row)
                self.assertFalse(valid)
                self.assertIn("Missing required field", error)

    def test_period_must_match_frequency(self):
        row = dict(self.row, period="2024-02")
        valid, error = validate_candidate_row(row)
        self.assertFalse(valid)
        self.assertIn("does not match frequency", error)

    def test_rejects_invalid_month_and_nonfinite_values(self):
        for changes in ({"period": "2024-13", "frequency": "M"}, {"value": float("inf")}):
            with self.subTest(changes=changes):
                valid, _ = validate_candidate_row(dict(self.row, **changes))
                self.assertFalse(valid)

    def test_rejects_deceptive_or_prohibited_hosts(self):
        for url in (
            "https://data.oecd.org@evil.example/path",
            "https://sub.cbr.ru/path",
            "https://sub.rosstat.gov.ru/data",
        ):
            with self.subTest(url=url):
                valid, error = validate_candidate_row(dict(self.row, source_url=url))
                self.assertFalse(valid)
                self.assertIsNotNone(error)

    def test_domain_name_containing_prohibited_text_is_not_misclassified(self):
        valid, error = validate_candidate_row(
            dict(self.row, source_url="https://notcbr.ru.example/path")
        )
        self.assertTrue(valid, error)

    def test_rejects_invalid_date_and_placeholder_citation(self):
        for changes in (
            {"observed_date": "2024-02-30"},
            {"citation": "unknown"},
        ):
            with self.subTest(changes=changes):
                valid, _ = validate_candidate_row(dict(self.row, **changes))
                self.assertFalse(valid)


if __name__ == "__main__":
    unittest.main()
