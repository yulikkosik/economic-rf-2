"""Validate one explicitly supplied source candidate and write an isolated copy."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Optional
from urllib.parse import urlparse

from first_cell import PROHIBITED_DOMAINS, validate_candidate_row


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TABLE = ROOT / "reports" / "block0051" / "table1.csv"
DEFAULT_OUTPUT = ROOT / "gemini-pilot" / "output" / "table1.csv"
DEFAULT_LINEAGE = ROOT / "reports" / "block0051" / "lineage.csv"
DEFAULT_EVIDENCE_DIR = ROOT / "gemini-pilot" / "output" / "evidence"


class IngestionError(Exception):
    """The candidate or the requested isolated write failed validation."""


def validate_https_source(url: str) -> None:
    parsed = urlparse(str(url).strip())
    try:
        parsed.port
    except ValueError as error:
        raise IngestionError("source URL has an invalid port") from error
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise IngestionError("source_url must be a valid HTTPS URL")
    host = parsed.hostname.lower().rstrip(".")
    if any(host == domain or host.endswith("." + domain) for domain in PROHIBITED_DOMAINS):
        raise IngestionError("prohibited official Russian source")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        validate_https_source(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def fetch_bytes(url: str, timeout: int = 30) -> bytes:
    validate_https_source(url)
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json,text/csv",
            "User-Agent": "economic-rf-independent-ingest/1.0",
        },
    )
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    with opener.open(request, timeout=timeout) as response:
        validate_https_source(response.geturl())
        if response.getcode() != 200:
            raise IngestionError(f"source returned HTTP {response.getcode()}")
        payload = response.read(10 * 1024 * 1024 + 1)
    if not payload:
        raise IngestionError("source returned an empty payload")
    if len(payload) > 10 * 1024 * 1024:
        raise IngestionError("source payload exceeds 10 MiB")
    return payload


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


def parse_candidate_payload(payload: bytes) -> list[Dict[str, Any]]:
    text = payload.decode("utf-8-sig")
    stripped = text.strip()
    if not stripped:
        raise IngestionError("source payload is empty")

    records: Iterable[Dict[str, Any]]
    if stripped.startswith(("{", "[")):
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
        record
        for record in records
        if str(record.get("indicator", "")).strip() == code
        and str(record.get("period", "")).strip() == period
    ]
    if not matches:
        raise IngestionError(f"candidate source has no record for {code}/{period}")
    if len(matches) != 1:
        raise IngestionError(f"candidate source contains duplicate records for {code}/{period}")
    candidate = dict(matches[0])
    valid, error = validate_candidate_row(candidate)
    if not valid:
        raise IngestionError(error or "candidate row validation failed")
    candidate["indicator"] = str(candidate["indicator"]).strip()
    candidate["period"] = str(candidate["period"]).strip()
    candidate["unit"] = str(candidate["unit"]).strip()
    candidate["frequency"] = str(candidate["frequency"]).strip().upper()
    candidate["source_url"] = str(candidate["source_url"]).strip()
    return candidate


def read_table(path: Path) -> tuple[list[str], list[Dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise IngestionError("table has no header")
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise IngestionError("table contains duplicate column names")
        rows = list(reader)
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise IngestionError("table contains a row with an inconsistent number of columns")
    if not {"code", "unit", "frequency"}.issubset(reader.fieldnames):
        raise IngestionError("table is missing required code, unit, or frequency columns")
    return reader.fieldnames, rows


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
        return any(
            str(row.get("code", "")).strip() == code
            and str(row.get("period", "")).strip() == period
            for row in reader
        )


def _write_new_file(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".ingest-", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temp_path, path)
        except FileExistsError as error:
            raise IngestionError(f"refusing to overwrite existing file: {path}") from error
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _archive_source(
    payload: bytes,
    candidate_url: str,
    source_url: str,
    evidence_dir: Path,
) -> tuple[str, str]:
    digest = hashlib.sha256(payload).hexdigest()
    payload_path = evidence_dir / f"source-{digest}.bin"
    manifest_path = evidence_dir / f"source-{digest}.json"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    if payload_path.exists():
        if payload_path.read_bytes() != payload:
            raise IngestionError("existing source archive does not match its SHA-256 name")
    else:
        _write_new_file(payload_path, payload)

    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise IngestionError("existing source manifest is unreadable") from error
        if (
            manifest.get("candidate_url") != candidate_url
            or manifest.get("source_url") != source_url
            or manifest.get("sha256") != digest
            or manifest.get("archive") != payload_path.name
        ):
            raise IngestionError("existing source archive has conflicting provenance")
    else:
        manifest = {
            "candidate_url": candidate_url,
            "source_url": source_url,
            "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sha256": digest,
            "archive": payload_path.name,
            "independent_review": "not_performed",
            "admitted": False,
        }
        _write_new_file(
            manifest_path,
            (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
    return str(payload_path), str(manifest_path)


def ingest_candidate(
    candidate_url: str,
    code: str,
    period: str,
    table_path: Path,
    output_path: Path,
    lineage_path: Optional[Path] = DEFAULT_LINEAGE,
    fetcher: Callable[[str], bytes] = fetch_bytes,
    evidence_dir: Path = DEFAULT_EVIDENCE_DIR,
) -> Dict[str, Any]:
    if not str(candidate_url).strip():
        raise IngestionError("blocked: candidate source URL is missing")
    candidate_url = str(candidate_url).strip()
    code = str(code).strip()
    period = str(period).strip()
    if not code or not period:
        raise IngestionError("indicator code and period are required")
    validate_https_source(candidate_url)
    if table_path.resolve() == output_path.resolve():
        raise IngestionError("output_path must be an isolated copy, not table1.csv")
    if output_path.exists():
        raise IngestionError(f"refusing to overwrite existing output: {output_path}")

    payload = fetcher(candidate_url)
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    if not isinstance(payload, bytes):
        raise IngestionError("source fetcher must return bytes")
    if len(payload) > 10 * 1024 * 1024:
        raise IngestionError("source payload exceeds 10 MiB")
    records = parse_candidate_payload(payload)
    candidate = select_candidate(records, code, period)
    validate_https_source(str(candidate["source_url"]))

    fieldnames, rows = read_table(table_path)
    if period not in fieldnames:
        raise IngestionError(f"table has no period column '{period}'")
    table_row = _find_row(rows, code)
    if str(table_row.get("unit", "")).strip() != str(candidate["unit"]).strip():
        raise IngestionError("candidate unit does not match table unit")
    if str(table_row.get("frequency", "")).strip().upper() != str(candidate["frequency"]).strip().upper():
        raise IngestionError("candidate frequency does not match table frequency")
    if str(table_row.get(period, "")).strip():
        raise IngestionError(f"refusing to overwrite existing value for {code}/{period}")
    if _lineage_duplicate(lineage_path, code, period):
        raise IngestionError(f"duplicate lineage observation exists for {code}/{period}")

    raw_value = str(candidate["value"]).strip()
    if len(raw_value) > 128:
        raise IngestionError("numeric value is too long")
    try:
        numeric = Decimal(raw_value)
    except InvalidOperation as error:
        raise IngestionError(f"invalid numeric value: {raw_value}") from error
    if not numeric.is_finite() or abs(numeric.adjusted()) > 100:
        raise IngestionError("numeric value must be finite and within a safe range")
    value_text = format(numeric, "f")

    table_row[period] = value_text
    period_columns = [
        name for name in fieldnames if re.fullmatch(r"\d{4}(?:-Q[1-4]|-(?:0[1-9]|1[0-2]))?", name)
    ]
    if "filled" in table_row:
        filled = sum(1 for name in period_columns if str(table_row.get(name, "")).strip())
        table_row["filled"] = str(filled)
        if "filled_pct" in table_row:
            try:
                expected = int(table_row.get("expected", ""))
            except (TypeError, ValueError) as error:
                raise IngestionError("table expected count is missing or invalid") from error
            if expected <= 0 or filled > expected:
                raise IngestionError("table expected count is inconsistent with its observations")
            table_row["filled_pct"] = str(round(filled * 100.0 / expected, 6))

    archive_path, manifest_path = _archive_source(
        payload,
        candidate_url,
        str(candidate["source_url"]),
        evidence_dir,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".table1-", suffix=".tmp", dir=output_path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temp_path, output_path)
        except FileExistsError as error:
            raise IngestionError(f"refusing to overwrite existing output: {output_path}") from error
    finally:
        if temp_path.exists():
            temp_path.unlink()

    return {
        "code": code,
        "period": period,
        "value": value_text,
        "unit": candidate["unit"],
        "frequency": candidate["frequency"],
        "source_url": candidate["source_url"],
        "candidate_url": candidate_url,
        "source_sha256": hashlib.sha256(payload).hexdigest(),
        "source_archive": archive_path,
        "evidence_manifest": manifest_path,
        "independent_review": "not_performed",
        "admitted": False,
        "observed_date": candidate["observed_date"],
        "citation": candidate["citation"],
        "output": str(output_path),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Safely ingest one explicit candidate into an isolated table copy")
    parser.add_argument("--candidate-url", required=True, help="Direct HTTPS JSON/CSV candidate payload")
    parser.add_argument("--code", required=True, help="Table-1 indicator code")
    parser.add_argument("--period", required=True, help="Existing table-1 period column")
    parser.add_argument("--table", type=Path, default=DEFAULT_TABLE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--lineage", type=Path, default=DEFAULT_LINEAGE)
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    return parser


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
            evidence_dir=args.evidence_dir,
        )
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (IngestionError, urllib.error.URLError, json.JSONDecodeError, UnicodeDecodeError, OSError) as error:
        print(f"blocked: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
