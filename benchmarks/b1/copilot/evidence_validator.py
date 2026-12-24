"""Validate and normalize local CSV evidence records."""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit


_REQUIRED_HEADERS = (
    "indicator",
    "period",
    "value",
    "source_url",
    "observed_at",
)
_INDICATOR_RE = re.compile(r"[A-Z][A-Z0-9_]*\Z")
_PERIOD_RE = re.compile(r"[0-9]{4}-[0-9]{2}\Z")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_DECIMAL_RE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)\Z")


def _canonical_decimal(raw_value: str) -> str | None:
    if not _DECIMAL_RE.fullmatch(raw_value):
        return None

    try:
        value = Decimal(raw_value)
    except InvalidOperation:
        return None

    if not value.is_finite():
        return None
    if value.is_zero():
        return "0"

    canonical = format(value, "f")
    if "." in canonical:
        canonical = canonical.rstrip("0").rstrip(".")
    return canonical


def _valid_url(raw_url: str) -> bool:
    if any(character.isspace() or ord(character) < 0x20 for character in raw_url):
        return False

    try:
        parsed = urlsplit(raw_url)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError:
        return False

    return parsed.scheme.lower() == "https" and bool(hostname)


def _valid_period(period: str) -> bool:
    if not _PERIOD_RE.fullmatch(period):
        return False
    try:
        date(int(period[:4]), int(period[5:]), 1)
    except ValueError:
        return False
    return True


def _valid_date(observed_at: str) -> bool:
    if not _DATE_RE.fullmatch(observed_at):
        return False
    try:
        date.fromisoformat(observed_at)
    except ValueError:
        return False
    return True


def validate_evidence_csv(csv_text: str) -> dict[str, object]:
    """Return accepted records, rejected data rows, and aggregate counts."""
    reader = csv.reader(io.StringIO(csv_text, newline=""), strict=True)
    try:
        headers = [header.strip() for header in next(reader)]
    except (StopIteration, csv.Error):
        return {
            "accepted": [],
            "rejected": [{"row": 0, "reason": "missing_header"}],
            "summary": {"accepted": 0, "rejected": 1, "duplicates": 0},
        }

    header_positions = {
        name: [index for index, header in enumerate(headers) if header == name]
        for name in _REQUIRED_HEADERS
    }
    if any(len(positions) != 1 for positions in header_positions.values()):
        return {
            "accepted": [],
            "rejected": [{"row": 0, "reason": "missing_header"}],
            "summary": {"accepted": 0, "rejected": 1, "duplicates": 0},
        }

    accepted: list[dict[str, str]] = []
    rejected: list[dict[str, int | str]] = []
    seen_keys: set[tuple[str, str, str]] = set()
    duplicates = 0
    data_row = 0

    while True:
        try:
            row = next(reader)
        except StopIteration:
            break
        except csv.Error:
            data_row += 1
            rejected.append({"row": data_row, "reason": "invalid_value"})
            break

        data_row += 1
        fields = {
            name: (
                row[header_positions[name][0]].strip()
                if header_positions[name][0] < len(row)
                else ""
            )
            for name in _REQUIRED_HEADERS
        }

        if not _INDICATOR_RE.fullmatch(fields["indicator"]):
            rejected.append({"row": data_row, "reason": "invalid_indicator"})
            continue
        if not _valid_period(fields["period"]):
            rejected.append({"row": data_row, "reason": "invalid_period"})
            continue

        canonical_value = _canonical_decimal(fields["value"])
        if canonical_value is None:
            rejected.append({"row": data_row, "reason": "invalid_value"})
            continue
        if not _valid_url(fields["source_url"]):
            rejected.append({"row": data_row, "reason": "invalid_url"})
            continue
        if not _valid_date(fields["observed_at"]):
            rejected.append({"row": data_row, "reason": "invalid_date"})
            continue

        key = (fields["indicator"], fields["period"], fields["source_url"])
        if key in seen_keys:
            rejected.append({"row": data_row, "reason": "duplicate"})
            duplicates += 1
            continue

        seen_keys.add(key)
        fields["value"] = canonical_value
        accepted.append(fields)

    return {
        "accepted": accepted,
        "rejected": rejected,
        "summary": {
            "accepted": len(accepted),
            "rejected": len(rejected),
            "duplicates": duplicates,
        },
    }
