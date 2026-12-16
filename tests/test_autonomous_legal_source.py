"""Offline tests for the EUR-Lex legal-source adapter."""
import unittest
from unittest.mock import patch

from scripts.dispatcher import autonomous_legal_source as source


ACT_HTML = (
    "<!doctype html><html><head><title>Commission Implementing Regulation "
    "(EU) 2022/1446</title></head><body><p>CELEX:32022R1446</p>"
    "<p>Regulation (EU) No 269/2014. Annex I is amended by adding the "
    "following persons.</p>" + "<p>Legal text and provisions.</p>" * 80 +
    "</body></html>"
)


class Response:
    url = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32022R1446"

    def __init__(self, content):
        self.content = content

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, size):
        return self.content[:size]


class AutonomousLegalSourceTests(unittest.TestCase):
    def test_builds_official_celex_content_url(self):
        self.assertEqual(
            source.source_url("2022/1446"),
            "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32022R1446",
        )

    @patch("scripts.dispatcher.autonomous_legal_source.urllib.request.urlopen")
    def test_fetch_requests_and_returns_eur_lex_content(self, urlopen):
        urlopen.return_value = Response(ACT_HTML.encode())

        content, final_url = source.fetch(source.source_url("2022/1446"))

        self.assertEqual(content, ACT_HTML.encode())
        self.assertEqual(final_url, Response.url)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("User-agent"), "EconomicRFIndependentResearch/1.0")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 30)

    @patch("scripts.dispatcher.autonomous_legal_source.urllib.request.urlopen")
    def test_fetch_rejects_unapproved_redirect(self, urlopen):
        response = Response(ACT_HTML.encode())
        response.url = "https://example.org/legal-act"
        urlopen.return_value = response
        with self.assertRaisesRegex(ValueError, "unapproved EUR-Lex redirect"):
            source.fetch(source.source_url("2022/1446"))

    @patch("scripts.dispatcher.autonomous_legal_source.urllib.request.urlopen")
    def test_fetch_rejects_oversized_document(self, urlopen):
        urlopen.return_value = Response(b"x" * 4_000_001)
        with self.assertRaisesRegex(ValueError, "oversized"):
            source.fetch(source.source_url("2022/1446"))

    def test_validates_html_and_rejects_plain_text(self):
        page = source.classify_document(ACT_HTML.encode(), Response.url)
        self.assertIn("2022/1446", page)
        with self.assertRaisesRegex(ValueError, "SOURCE_NOT_HTML"):
            source.classify_document(("x" * 600).encode(), Response.url)

    def test_rejects_antibot_html(self):
        challenge = (
            "<html><body>Verify that you are not a robot. "
            + "Enable JavaScript and then reload. " * 40
            + "</body></html>"
        )
        with self.assertRaisesRegex(ValueError, "SOURCE_BLOCKED"):
            source.classify_document(challenge.encode(), Response.url)

    def test_identifies_expected_legal_act_and_rejects_wrong_act(self):
        page = source.classify_document(ACT_HTML.encode(), Response.url)
        source.verify_act_identity(page, "2022/1446")
        with self.assertRaisesRegex(ValueError, "SOURCE_WRONG_ACT"):
            source.verify_act_identity(page, "2022/1529")

    def test_zero_new_cells_fail_admission_but_source_validation_is_not_admission(self):
        receipt = {"new_cells": 0, "existing_cell": "3"}
        with self.assertRaisesRegex(SystemExit, "requires at least one new cell"):
            source.enforce_admission_gate(receipt)
        source.enforce_admission_gate(receipt, validate_only=True)


if __name__ == "__main__":
    unittest.main()
