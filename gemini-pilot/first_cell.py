"""Validation for a single proposed table-1 observation."""

import math
import re
from datetime import datetime
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse


REQUIRED_FIELDS = (
    "indicator",
    "period",
    "value",
    "unit",
    "frequency",
    "source_url",
    "observed_date",
    "citation",
)
SUSPICIOUS_CITATIONS = {"none", "n/a", "unknown", "tbd", "pending", "test", "fabricated"}
SUSPICIOUS_DOMAINS = {"example.com", "test.com", "localhost"}
PROHIBITED_DOMAINS = {
    "rosstat.gov.ru",
    "cbr.ru",
    "government.ru",
    "kremlin.ru",
    "gov.ru",
}
PERIOD_FREQUENCIES = {
    "year": "Y",
    "quarter": "Q",
    "month": "M",
}


def _period_frequency(period: str) -> Optional[str]:
    if re.fullmatch(r"\d{4}", period):
        return PERIOD_FREQUENCIES["year"]
    if re.fullmatch(r"\d{4}-Q[1-4]", period):
        return PERIOD_FREQUENCIES["quarter"]
    if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
        return PERIOD_FREQUENCIES["month"]
    return None


def _is_domain_or_subdomain(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def validate_candidate_row(row: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Validate a candidate's fields and internal period/frequency consistency."""
    if not isinstance(row, dict):
        return False, "Candidate row must be a dictionary."

    for field in REQUIRED_FIELDS:
        if field not in row or row[field] is None:
            return False, f"Missing required field: {field}"
        if not str(row[field]).strip():
            return False, f"Field '{field}' cannot be empty."

    indicator = str(row["indicator"]).strip()
    if len(indicator) < 2:
        return False, "Indicator name is too short or invalid."

    period = str(row["period"]).strip()
    period_frequency = _period_frequency(period)
    if period_frequency is None:
        return False, f"Invalid period format: '{period}'."
    frequency = str(row["frequency"]).strip().upper()
    if frequency not in {"M", "Q", "Y"}:
        return False, f"Invalid frequency: '{row['frequency']}'."
    if frequency != period_frequency:
        return False, f"Period '{period}' does not match frequency '{frequency}'."

    if isinstance(row["value"], bool):
        return False, "Numeric value must be finite."
    try:
        numeric_value = float(row["value"])
    except (ValueError, TypeError, OverflowError):
        return False, f"Invalid numeric value: '{row['value']}'."
    if not math.isfinite(numeric_value):
        return False, "Numeric value must be finite."

    url = str(row["source_url"]).strip()
    parsed = urlparse(url)
    try:
        parsed.port
    except ValueError:
        return False, f"Invalid source URL: '{url}'."
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        return False, f"Source URL must be a valid HTTPS URL: '{url}'."
    host = parsed.hostname.lower().rstrip(".")
    if any(_is_domain_or_subdomain(host, domain) for domain in SUSPICIOUS_DOMAINS):
        return False, f"Suspicious or test domain detected in source URL: '{url}'."
    if any(_is_domain_or_subdomain(host, domain) for domain in PROHIBITED_DOMAINS):
        return False, f"Prohibited official Russian source: '{url}'."

    observed_date = str(row["observed_date"]).strip()
    try:
        datetime.strptime(observed_date, "%Y-%m-%d")
    except ValueError:
        return False, f"Observed date must be in YYYY-MM-DD format: '{observed_date}'."

    citation = str(row["citation"]).strip().lower()
    if citation in SUSPICIOUS_CITATIONS:
        return False, f"Invalid or fabricated citation provenance: '{row['citation']}'."
    if len(citation) < 10:
        return False, "Citation is too brief to be a valid independent source evidence reference."

    return True, None
