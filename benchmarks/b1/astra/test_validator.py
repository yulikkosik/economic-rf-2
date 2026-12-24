"""Run from the repository root with unittest discover."""

import unittest

if __package__:
    from .validator import validate_evidence_csv
else:
    from validator import validate_evidence_csv


HEADER = "indicator,period,value,source_url,observed_at"
ROW = "A_1,2024-02,10.00,https://example.org,2024-02-29"


def validate(*rows):
    return validate_evidence_csv("\r\n".join((HEADER, *rows)))


class EvidenceTests(unittest.TestCase):
    def assert_bad_field(self, index, reason, values):
        for raw in values:
            with self.subTest(raw=raw):
                cells = ROW.split(",")
                cells[index] = raw
                result = validate(",".join(cells))
                self.assertEqual(result["rejected"], [{"row": 1, "reason": reason}])
                self.assertEqual(result["accepted"], [])

    def test_empty_or_missing_header(self):
        for csv_text in ("", "  ", ROW, HEADER.rsplit(",", 1)[0] + "\n" + ROW):
            with self.subTest(csv_text=csv_text):
                self.assertEqual(validate_evidence_csv(csv_text), {
                    "accepted": [], "rejected": [{"row": 0, "reason": "missing_header"}],
                    "summary": {"accepted": 0, "rejected": 1, "duplicates": 0},
                })

    def test_header_only(self):
        self.assertEqual(validate()["summary"], {"accepted": 0, "rejected": 0, "duplicates": 0})

    def test_reordered_fields_bom_trim_and_extras(self):
        result = validate_evidence_csv(
            "\ufeffobserved_at, source_url ,note,period,indicator,value\n"
            " 2024-02-29 , HTTPS://Example.org/x , , 2024-02 , A_1 , +0010.000 "
        )
        self.assertEqual(result["accepted"], [{
            "indicator": "A_1", "period": "2024-02", "value": "10",
            "source_url": "HTTPS://Example.org/x", "observed_at": "2024-02-29",
        }])

    def test_quoted_commas_escaped_quotes_and_logical_rows(self):
        result = validate_evidence_csv(
            HEADER + ',note\r\n"A_1",2024-02,"10","https://example.org/a,b",'
            '2024-02-29,"line ""one""\r\nline two"\r\n' + ROW.replace("A_1", "a") + ",x"
        )
        self.assertEqual(result["accepted"][0]["source_url"], "https://example.org/a,b")
        self.assertEqual(result["rejected"], [{"row": 2, "reason": "invalid_indicator"}])

    def test_indicator_grammar(self):
        self.assert_bad_field(0, "invalid_indicator", ("a", "1ABC", "_X", "A-B", "Я", "A٢"))

    def test_period_bounds_and_exact_format(self):
        self.assert_bad_field(1, "invalid_period", (
            "2024-00", "2024-13", "2024-2", "0000-01", "202402", "２０２４-02",
        ))

    def test_leap_year_and_exact_date_format(self):
        self.assertEqual(validate(ROW)["summary"]["accepted"], 1)
        self.assert_bad_field(4, "invalid_date", (
            "2023-02-29", "1900-02-29", "2024-04-31", "2024-2-29", "20240229", "2024-W09-4",
        ))

    def test_non_finite_or_invalid_numbers(self):
        self.assert_bad_field(2, "invalid_value", (
            "NaN", "-Infinity", "+inf", "1_000", ".", "--3", "1e9999", '"3,14"', "１２",
        ))

    def test_exact_digits_and_signed_zero(self):
        for raw, expected in (
            ("-0", "0"), ("-.000", "0"), ("+00.00100", "0.001"), ("-00100.", "-100"),
            ("1234567890123456789012345678901234567890.0100", "1234567890123456789012345678901234567890.01"),
        ):
            with self.subTest(raw=raw):
                result = validate(ROW.replace("10.00", raw))
                self.assertEqual(result["accepted"][0]["value"], expected)

    def test_bad_urls_do_not_raise(self):
        self.assert_bad_field(3, "invalid_url", (
            "http://example.org", "https:///path", "https://:443", "https://user@",
            "https://[bad", "https://a b/", "https://a:65536", '"https://a\nb/"',
        ))

    def test_empty_fields(self):
        for index, reason in enumerate((
            "invalid_indicator", "invalid_period", "invalid_value", "invalid_url", "invalid_date",
        )):
            self.assert_bad_field(index, reason, ("", "   "))

    def test_short_and_blank_rows(self):
        result = validate("", "A_1,2024-02", ROW)
        self.assertEqual(result["rejected"], [
            {"row": 1, "reason": "invalid_indicator"}, {"row": 2, "reason": "invalid_value"},
        ])
        self.assertEqual(len(result["accepted"]), 1)

    def test_priority_precedes_duplicate_check(self):
        result = validate(ROW, "bad,0,bad,bad,bad", "A,0,bad,bad,bad", "A,2024-02,x,bad,bad",
                          "A,2024-02,1,bad,bad", ROW.replace("29", "30"), ROW)
        self.assertEqual([r["reason"] for r in result["rejected"]], [
            "invalid_indicator", "invalid_period", "invalid_value", "invalid_url", "invalid_date", "duplicate",
        ])
        self.assertEqual(result["summary"], {"accepted": 1, "rejected": 6, "duplicates": 1})

    def test_first_valid_record_wins_after_trimming(self):
        result = validate(ROW.replace("10.00", "NaN"), ROW, " " + ROW.replace("10.00", "2").replace(".org", ".org  "))
        self.assertEqual([r["value"] for r in result["accepted"]], ["10"])
        self.assertEqual(result["rejected"], [
            {"row": 1, "reason": "invalid_value"}, {"row": 3, "reason": "duplicate"},
        ])

    def test_order_and_distinct_keys(self):
        result = validate(ROW, ROW.replace("A_1", "B"), ROW.replace(".org", ".net"), ROW.replace("02,", "01,"))
        self.assertEqual([r["indicator"] for r in result["accepted"]], ["A_1", "B", "A_1", "A_1"])
        self.assertEqual(result["rejected"], [])

    def test_determinism_and_independent_results(self):
        result = validate(ROW, ROW)
        self.assertEqual(result, validate(ROW, ROW))
        result["accepted"][0]["value"] = "changed"
        self.assertEqual(validate(ROW, ROW)["accepted"][0]["value"], "10")

    def test_unterminated_quote(self):
        result = validate(ROW, '"broken')
        self.assertEqual(result["rejected"], [{"row": 2, "reason": "invalid_indicator"}])
