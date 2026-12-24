"""Validate local CSV evidence without I/O or changes to global settings."""

import csv
import re
from datetime import date
from io import StringIO
from urllib.parse import urlsplit


_FIELDS = ("indicator", "period", "value", "source_url", "observed_at")
_INDICATOR = re.compile(r"[A-Z][A-Z0-9_]*")
_MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


def _canonical_number(raw: str) -> str:
    """Work on validated digits directly to avoid rounding and negative zero."""
    whole, _, fraction = raw.lstrip("+-").partition(".")
    whole = whole.lstrip("0") or "0"
    fraction = fraction.rstrip("0")
    magnitude = f"{whole}.{fraction}" if fraction else whole
    return "-" + magnitude if raw.startswith("-") and magnitude != "0" else magnitude


def _valid_url(raw: str) -> bool:
    # urlsplit silently removes embedded tabs and newlines.
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in raw):
        return False
    try:
        url = urlsplit(raw)
        if url.scheme != "https" or not url.hostname or "\\" in url.netloc:
            return False
        # Accessing .port also checks malformed and out-of-range port numbers.
        return url.port is None or url.port >= 0
    except ValueError:
        return False


def _problem(record: dict[str, str]) -> str | None:
    if not _INDICATOR.fullmatch(record["indicator"]):
        return "invalid_indicator"
    month = record["period"]
    if not _MONTH.fullmatch(month) or month.startswith("0000"):
        return "invalid_period"
    if not _NUMBER.fullmatch(record["value"]):
        return "invalid_value"
    if not _valid_url(record["source_url"]):
        return "invalid_url"
    observed = record["observed_at"]
    if not _DATE.fullmatch(observed):
        return "invalid_date"
    try:
        date.fromisoformat(observed)
    except ValueError:
        return "invalid_date"
    return None


def validate_evidence_csv(csv_text: str) -> dict:
    """Return accepted records, ordered rejections and counts for one CSV string."""
    reader = csv.reader(StringIO(csv_text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        header = [name.strip() for name in next(reader)]
    except (StopIteration, csv.Error):
        header = []
    if any(header.count(name) != 1 for name in _FIELDS):
        return {
            "accepted": [],
            "rejected": [{"row": 0, "reason": "missing_header"}],
            "summary": {"accepted": 0, "rejected": 1, "duplicates": 0},
        }

    indexes = {name: header.index(name) for name in _FIELDS}
    accepted, rejected = [], []
    seen = set()
    duplicates = 0
    row = 0
    while True:
        try:
            cells = next(reader)
        except StopIteration:
            break
        except csv.Error:
            # No trustworthy field boundaries remain for this logical record.
            cells = []
        row += 1
        record = {
            name: cells[i].strip() if i < len(cells) else ""
            for name, i in indexes.items()
        }
        reason = _problem(record)
        key = (record["indicator"], record["period"], record["source_url"])
        if reason is None and key in seen:
            reason = "duplicate"
            duplicates += 1
        if reason:
            rejected.append({"row": row, "reason": reason})
            continue
        seen.add(key)
        record["value"] = _canonical_number(record["value"])
        accepted.append(record)

    return {
        "accepted": accepted,
        "rejected": rejected,
        "summary": {
            "accepted": len(accepted),
            "rejected": len(rejected),
            "duplicates": duplicates,
        },
    }
