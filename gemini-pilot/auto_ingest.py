"""
Автономний добір і ізольований запис одного економічного показника.

Програма завантажує лише машиночитний JSON/CSV-кандидат за прямим HTTPS URL,
перевіряє доказ походження та схему таблиці і ніколи не змінює canonical table1.csv.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
import urllib.request
import urllib.error
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Optional, Tuple
from urllib.parse import urlparse

from first_cell import validate_candidate_row


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TABLE = ROOT / "reports" / "block0051" / "table1.csv"
DEFAULT_OUTPUT = ROOT / "gemini-pilot" / "isolated_table1.csv"
DEFAULT_LINEAGE = ROOT / "reports" / "block0051" / "lineage.csv"

BANNED_SOURCE_MARKERS = (
    "rosstat",
    "cbr.ru",
    "government.ru",
    "kremlin.ru",
    "gov.ru",
)


class IngestionError(Exception):
    """Кандидат не пройшов перевірку або цільову клітинку неможливо безпечно записати."""


def validate_https_source(url: str) -> None:
    parsed = urlparse(str(url).strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise IngestionError("source_url must be an HTTPS URL")
    host = parsed.hostname.lower()
    if any(marker in host for marker in BANNED_SOURCE_MARKERS):
        raise IngestionError("prohibited official Russian source")


def fetch_bytes(url: str, timeout: int = 30) -> bytes:
    validate_https_source(url)
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json,text/csv,*/*", "User-Agent": "economic-rf-independent-ingest/1.0"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if getattr(response, "status", 200) != 200:
            raise IngestionError(f"source returned HTTP {response.status}")
        data = response.read()
    if not data:
        raise IngestionError("source returned an empty payload")
    if len(data) > 10 * 1024 * 1024:
        raise IngestionError("source payload exceeds 10 MiB")
    return data


def _normalize_record(record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "indicator": record.get("code", record.get("indicator")),
        "period": record.get("period"),
        "value": record.get("value", record.get("value_thousand_tonnes")),
        "unit": record.get("unit"),
        "frequency": record.get("frequency"),
        "source_url": record.get("source_url"),
        "observed_date": record.get("observed_date", record.get("publication_date")),
        "citation": record.get("citation", record.get("source_kind")),
    }


def parse_candidate_payload(payload: bytes, content_type: str = "") -> list[Dict[str, Any]]:
    text = payload.decode("utf-8-sig")
    stripped = text.strip()
    if not stripped:
        raise IngestionError("source payload is empty")

    records: Iterable[Dict[str, Any]]
    if "json" in content_type.lower() or stripped.startswith(("{", "[")):
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            for key in ("data", "records", "observations", "candidates"):
                if isinstance(parsed.get(key), list):
                    parsed = parsed[key]
                    break
        if isinstance(parsed, dict):
            records = [parsed]
        elif isinstance(parsed, list):
            records = parsed
        else:
            raise IngestionError("JSON payload must contain an object or array")
    else:
        records = list(csv.DictReader(io.StringIO(stripped)))

    normalized = []
    for record in records:
        if not isinstance(record, dict):
            raise IngestionError("candidate payload contains a non-object record")
        normalized.append(_normalize_record(record))
    if not normalized:
        raise IngestionError("candidate payload contains no records")
    return normalized


def select_candidate(records: list[Dict[str, Any]], code: str, period: str) -> Dict[str, Any]:
    matches = [
        record for record in records
        if str(record.get("indicator", "")).strip() == code
        and str(record.get("period", "")).strip() == period
    ]
    if not matches:
        raise IngestionError(f"candidate source has no record for {code}/{period}")
    if len(matches) != 1:
        raise IngestionError(f"candidate source contains duplicate records for {code}/{period}")
    candidate = matches[0]
    valid, error = validate_candidate_row(candidate)
    if not valid:
        raise IngestionError(error or "candidate row validation failed")
    return candidate


def read_table(path: Path) -> tuple[list[str], list[Dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise IngestionError("table has no header")
        rows = list(reader)
    return reader.fieldnames, rows


def _period_column(fieldnames: list[str], period: str) -> str:
    if period not in fieldnames:
        raise IngestionError(f"table has no period column '{period}'")
    return period


def _find_row(rows: list[Dict[str, str]], code: str) -> Dict[str, str]:
    matches = [row for row in rows if row.get("code", "").strip() == code]
    if not matches:
        raise IngestionError(f"table has no indicator row '{code}'")
    if len(matches) != 1:
        raise IngestionError(f"table contains duplicate indicator rows '{code}'")
    return matches[0]


def _lineage_duplicate(lineage_path: Optional[Path], code: str, period: str) -> bool:
    if lineage_path is None or not lineage_path.exists():
        return False
    with lineage_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if (
                str(row.get("code", "")).strip() == code
                and str(row.get("period", "")).strip() == period
                and any(str(row.get(field, "")).strip() for field in ("value", "observation", "filled"))
            ):
                return True
    return False


def ingest_candidate(
    candidate_url: str,
    code: str,
    period: str,
    table_path: Path,
    output_path: Path,
    lineage_path: Optional[Path] = DEFAULT_LINEAGE,
    fetcher: Callable[[str], bytes] = fetch_bytes,
) -> Dict[str, Any]:
    if not str(candidate_url).strip():
        raise IngestionError("blocked: candidate source URL is missing")
    if table_path.resolve() == output_path.resolve():
        raise IngestionError("output_path must be an isolated copy, not table1.csv")

    payload = fetcher(candidate_url)
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    records = parse_candidate_payload(payload)
    candidate = select_candidate(records, code, period)

    validate_https_source(str(candidate["source_url"]))

    fieldnames, rows = read_table(table_path)
    period_column = _period_column(fieldnames, period)
    table_row = _find_row(rows, code)

    if str(table_row.get("unit", "")).strip() != str(candidate["unit"]).strip():
        raise IngestionError("candidate unit does not match table unit")
    if str(table_row.get("frequency", "")).strip().upper() != str(candidate["frequency"]).strip().upper():
        raise IngestionError("candidate frequency does not match table frequency")
    if str(table_row.get(period_column, "")).strip():
        raise IngestionError(f"refusing to overwrite existing value for {code}/{period}")
    if _lineage_duplicate(lineage_path, code, period):
        raise IngestionError(f"duplicate lineage observation exists for {code}/{period}")

    numeric = float(candidate["value"])
    if not math.isfinite(numeric):
        raise IngestionError("numeric value must be finite")

    table_row[period_column] = format(numeric, ".15g")
    if "filled" in table_row:
        period_names = [
            name for name in fieldnames
            if re.fullmatch(r"\d{4}(?:-Q[1-4]|-\d{2})?", name)
        ]
        filled = sum(1 for name in period_names if str(table_row.get(name, "")).strip())
        table_row["filled"] = str(filled)
        if "expected" in table_row:
            try:
                expected = int(table_row["expected"])
            except (TypeError, ValueError):
                expected = len(period_names)
            table_row["filled_pct"] = str(round(filled * 100.0 / expected, 6) if expected else 0.0)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".table1-", suffix=".tmp", dir=output_path.parent)
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with temp_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, output_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()

    return {
        "code": code,
        "period": period,
        "value": numeric,
        "unit": candidate["unit"],
        "frequency": candidate["frequency"],
        "source_url": candidate["source_url"],
        "source_sha256": hashlib.sha256(payload).hexdigest(),
        "observed_date": candidate["observed_date"],
        "citation": candidate["citation"],
        "output": str(output_path),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Safe independent table 1 ingestion")
    parser.add_argument("--candidate-url", required=True, help="Direct HTTPS JSON/CSV candidate payload")
    parser.add_argument("--code", required=True, help="Table1 indicator code")
    parser.add_argument("--period", required=True, help="Table1 period column")
    parser.add_argument("--table", type=Path, default=DEFAULT_TABLE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--lineage", type=Path, default=DEFAULT_LINEAGE)
    parser.add_argument("--provenance-output", type=Path)
    return parser


def _write_json_atomic(path: Path, document: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".provenance-", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(document, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = ingest_candidate(
            candidate_url=args.candidate_url,
            code=args.code,
            period=args.period,
            table_path=args.table,
            output_path=args.output,
            lineage_path=args.lineage,
        )
        if args.provenance_output:
            _write_json_atomic(args.provenance_output, result)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (IngestionError, urllib.error.URLError, json.JSONDecodeError, UnicodeDecodeError) as error:
        print(f"blocked: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
