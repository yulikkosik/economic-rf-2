import unittest

from evidence_validator import validate_evidence_csv


HEADER = "indicator,period,value,source_url,observed_at"
VALID_ROW = "GDP,2024-02,12.3400,https://example.com/source,2024-02-29"


class ValidateEvidenceCsvTests(unittest.TestCase):
    def test_accepts_and_normalizes_a_valid_record(self):
        result = validate_evidence_csv(f"{HEADER}\n{VALID_ROW}\n")
        self.assertEqual(
            result["accepted"],
            [
                {
                    "indicator": "GDP",
                    "period": "2024-02",
                    "value": "12.34",
                    "source_url": "https://example.com/source",
                    "observed_at": "2024-02-29",
                }
            ],
        )
        self.assertEqual(result["summary"], {"accepted": 1, "rejected": 0, "duplicates": 0})

    def test_trims_fields_but_preserves_url_after_trimming(self):
        row = " GDP , 2024-02 , +001.500 , https://example.com/report , 2024-02-29 "
        result = validate_evidence_csv(f"{HEADER}\n{row}")
        self.assertEqual(result["accepted"][0]["value"], "1.5")
        self.assertEqual(result["accepted"][0]["source_url"], "https://example.com/report")

    def test_accepts_arbitrary_header_order_and_ignores_extra_columns(self):
        text = "extra,observed_at,source_url,value,indicator,period\nx,2024-02-29,https://example.com,2,GDP,2024-02"
        result = validate_evidence_csv(text)
        self.assertEqual(result["accepted"][0]["indicator"], "GDP")
        self.assertEqual(list(result["accepted"][0]), ["indicator", "period", "value", "source_url", "observed_at"])

    def test_supports_quoted_commas_and_embedded_newlines_in_extra_fields(self):
        text = (
            f'{HEADER},note\nGDP,2024-02,1,https://example.com,2024-02-29,"a, quoted\nnote"\n'
            "1BAD,2024-02,1,https://example.com,2024-02-29,invalid indicator"
        )
        result = validate_evidence_csv(text)
        self.assertEqual(result["summary"]["accepted"], 1)
        self.assertEqual(result["rejected"], [{"row": 2, "reason": "invalid_indicator"}])

    def test_rejects_missing_header_and_empty_csv(self):
        for text in ("", "indicator,period,value,source_url\nGDP,2024-02,1,https://example.com"):
            with self.subTest(text=text):
                result = validate_evidence_csv(text)
                self.assertEqual(result["rejected"], [{"row": 0, "reason": "missing_header"}])

    def test_rejects_ambiguous_duplicate_required_header(self):
        result = validate_evidence_csv(f"{HEADER},indicator\n{VALID_ROW},GDP")
        self.assertEqual(result["rejected"], [{"row": 0, "reason": "missing_header"}])

    def test_rejects_invalid_indicator(self):
        result = validate_evidence_csv(f"{HEADER}\n1GDP,2024-02,1,https://example.com,2024-02-29")
        self.assertEqual(result["rejected"][0]["reason"], "invalid_indicator")

    def test_rejects_invalid_and_out_of_range_periods(self):
        for period in ("2024-00", "2024-13", "2024-2", "2024-02-01"):
            with self.subTest(period=period):
                row = f"GDP,{period},1,https://example.com,2024-02-29"
                self.assertEqual(validate_evidence_csv(f"{HEADER}\n{row}")["rejected"][0]["reason"], "invalid_period")

    def test_accepts_signed_decimal_and_canonicalizes_negative_zero(self):
        result = validate_evidence_csv(
            f"{HEADER}\nGDP,2024-02,-.500,https://example.com,2024-02-29\n"
            "CPI,2024-02,-0.000,https://example.com,2024-02-29"
        )
        self.assertEqual([row["value"] for row in result["accepted"]], ["-0.5", "0"])

    def test_rejects_nan_infinity_and_exponent_notation(self):
        for value in ("NaN", "Infinity", "-Infinity", "1e3", "."):
            with self.subTest(value=value):
                row = f"GDP,2024-02,{value},https://example.com,2024-02-29"
                self.assertEqual(validate_evidence_csv(f"{HEADER}\n{row}")["rejected"][0]["reason"], "invalid_value")

    def test_rejects_non_https_or_hostless_urls(self):
        for url in ("http://example.com", "https:///path", "https://", "https://example.com:bad"):
            with self.subTest(url=url):
                row = f"GDP,2024-02,1,{url},2024-02-29"
                self.assertEqual(validate_evidence_csv(f"{HEADER}\n{row}")["rejected"][0]["reason"], "invalid_url")

    def test_rejects_invalid_calendar_date_but_accepts_leap_day(self):
        accepted = validate_evidence_csv(f"{HEADER}\nGDP,2024-02,1,https://example.com,2024-02-29")
        rejected = validate_evidence_csv(f"{HEADER}\nGDP,2023-02,1,https://example.com,2023-02-29")
        self.assertEqual(accepted["summary"]["accepted"], 1)
        self.assertEqual(rejected["rejected"][0]["reason"], "invalid_date")

    def test_rejects_empty_fields_in_validation_priority_order(self):
        row = ",, , ,"
        result = validate_evidence_csv(f"{HEADER}\n{row}")
        self.assertEqual(result["rejected"][0]["reason"], "invalid_indicator")

    def test_validation_priority_prefers_period_to_value(self):
        row = "GDP,2024-13,NaN,http://example.com,2024-02-29"
        result = validate_evidence_csv(f"{HEADER}\n{row}")
        self.assertEqual(result["rejected"][0]["reason"], "invalid_period")

    def test_rejects_short_rows_using_first_invalid_field(self):
        result = validate_evidence_csv(f"{HEADER}\nGDP,2024-02")
        self.assertEqual(result["rejected"][0]["reason"], "invalid_value")

    def test_rejects_duplicates_and_keeps_the_first_record(self):
        first = "GDP,2024-02,1.00,https://example.com,2024-02-29"
        second = "GDP,2024-02,9,https://example.com,2024-03-01"
        result = validate_evidence_csv(f"{HEADER}\n{first}\n{second}")
        self.assertEqual(len(result["accepted"]), 1)
        self.assertEqual(result["accepted"][0]["value"], "1")
        self.assertEqual(result["rejected"], [{"row": 2, "reason": "duplicate"}])
        self.assertEqual(result["summary"]["duplicates"], 1)

    def test_keeps_accepted_and_rejected_rows_in_file_order(self):
        text = f"{HEADER}\n{VALID_ROW}\n1BAD,2024-02,1,https://example.com,2024-02-29\nCPI,2024-03,2,https://example.com,2024-03-31"
        result = validate_evidence_csv(text)
        self.assertEqual([row["indicator"] for row in result["accepted"]], ["GDP", "CPI"])
        self.assertEqual([row["row"] for row in result["rejected"]], [2])

    def test_is_deterministic_and_has_no_state_between_calls(self):
        text = f"{HEADER}\n{VALID_ROW}"
        self.assertEqual(validate_evidence_csv(text), validate_evidence_csv(text))


if __name__ == "__main__":
    unittest.main()
