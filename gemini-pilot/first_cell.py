"""
First cell validator for gemini-pilot.
Validates candidate CSV rows for indicator, period, numeric value, https source URL,
observed date, and independent source evidence citation, rejecting fabricated/missing provenance.
"""

import re
import math
from datetime import datetime
from typing import Dict, Any, Tuple, Optional

REQUIRED_FIELDS = [
    "indicator",
    "period",
    "value",
    "unit",
    "frequency",
    "source_url",
    "observed_date",
    "citation"
]

SUSPICIOUS_CITATIONS = {"none", "n/a", "unknown", "tbd", "pending", "test", "fabricated"}
SUSPICIOUS_DOMAINS = {"example.com", "test.com", "localhost"}
PROHIBITED_DOMAINS = ("rosstat.gov.ru", "cbr.ru", "government.ru", "kremlin.ru")
ALLOWED_FREQUENCIES = {"M", "Q", "Y"}

def validate_candidate_row(row: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """
    Safely validates a local CSV candidate row.
    Returns (is_valid, error_message).
    """
    if not isinstance(row, dict):
        return False, "Candidate row must be a dictionary."

    # Check required fields
    for field in REQUIRED_FIELDS:
        if field not in row or row[field] is None:
            return False, f"Missing required field: {field}"
        
        val_str = str(row[field]).strip()
        if not val_str:
            return False, f"Field '{field}' cannot be empty."

    # 1. Indicator validation
    indicator = str(row["indicator"]).strip()
    if len(indicator) < 2:
        return False, "Indicator name is too short or invalid."

    unit = str(row["unit"]).strip()
    if len(unit) < 1:
        return False, "Unit cannot be empty."

    frequency = str(row["frequency"]).strip().upper()
    if frequency not in ALLOWED_FREQUENCIES:
        return False, f"Invalid frequency: '{row['frequency']}'."

    # 2. Period validation (e.g., 2024, 2024-Q1, 2024-12)
    period = str(row["period"]).strip()
    period_match = re.fullmatch(r"(\d{4})(?:-(Q[1-4]|(0[1-9]|1[0-2])))?", period)
    if not period_match:
        return False, f"Invalid period format: '{period}'."

    # 3. Numeric value validation
    raw_value = row["value"]
    try:
        numeric_value = float(raw_value)
        if not math.isfinite(numeric_value):
            return False, "Numeric value must be finite."
    except (ValueError, TypeError):
        return False, f"Invalid numeric value: '{raw_value}'."

    # 4. HTTPS source URL validation
    url = str(row["source_url"]).strip()
    if not url.startswith("https://"):
        return False, f"Source URL must start with 'https://': '{url}'."
    
    for domain in SUSPICIOUS_DOMAINS:
        if domain in url.lower():
            return False, f"Suspicious or test domain detected in source URL: '{url}'."
    if any(domain in url.lower() for domain in PROHIBITED_DOMAINS):
        return False, f"Prohibited official Russian source: '{url}'."

    # 5. Observed date validation
    obs_date = str(row["observed_date"]).strip()
    try:
        datetime.strptime(obs_date, "%Y-%m-%d")
    except ValueError:
        return False, f"Observed date must be in YYYY-MM-DD format: '{obs_date}'."

    # 6. Independent source evidence citation validation
    citation = str(row["citation"]).strip().lower()
    if citation in SUSPICIOUS_CITATIONS:
        return False, f"Invalid or fabricated citation provenance: '{row['citation']}'."
    
    if len(citation) < 10:
        return False, "Citation is too brief to be a valid independent source evidence reference."

    return True, None
