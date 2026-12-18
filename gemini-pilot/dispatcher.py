"""Dispatch source-adapter candidates through the isolated auto-ingest path."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
import urllib.error
from itertools import islice
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Protocol

from auto_ingest import (
    DEFAULT_EVIDENCE_DIR,
    DEFAULT_LINEAGE,
    DEFAULT_TABLE,
    IngestionError,
    ingest_candidate,
)


MAX_RETRIES = 5
MAX_RETRY_DELAY_SECONDS = 30.0
MAX_CANDIDATES = 64


@dataclass(frozen=True)
class CandidateRequest:
    """One cell and candidate payload URL supplied by a source adapter."""

    candidate_url: str
    code: str
    period: str


class SourceAdapter(Protocol):
    """Adapter contract for discovering candidates and fetching their payloads."""

    def candidates(self) -> Iterable[CandidateRequest]:
        """Return the candidate requests to process."""

    def fetch(self, url: str) -> bytes:
        """Fetch a candidate payload; transient failures should raise URLError."""


def _retryable(error: Exception) -> bool:
    if isinstance(error, urllib.error.HTTPError):
        return error.code in {408, 429} or error.code >= 500
    return isinstance(error, (urllib.error.URLError, TimeoutError))


def _ingest_with_retries(
    request: CandidateRequest,
    *,
    adapter: SourceAdapter,
    table_path: Path,
    output_path: Path,
    lineage_path: Path,
    evidence_dir: Path,
    max_retries: int,
    retry_delay_seconds: float,
    sleep: Callable[[float], None],
) -> dict:
    for attempt in range(max_retries + 1):
        try:
            return ingest_candidate(
                candidate_url=request.candidate_url,
                code=request.code,
                period=request.period,
                table_path=table_path,
                output_path=output_path,
                lineage_path=lineage_path,
                fetcher=adapter.fetch,
                evidence_dir=evidence_dir,
            )
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt >= max_retries or not _retryable(error):
                raise
            sleep(min(retry_delay_seconds * (2**attempt), MAX_RETRY_DELAY_SECONDS))
    raise AssertionError("bounded retry loop exited unexpectedly")


def _write_artifact(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=".dispatch-", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temp_path, path)
        except FileExistsError as error:
            raise IngestionError(f"refusing to overwrite existing artifact: {path}") from error
        fd_dir = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd_dir)
        finally:
            os.close(fd_dir)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _reserve_result(path: Path) -> None:
    # A known or unrecognized previous result is never blindly retried.
    if os.path.lexists(path):
        raise IngestionError(f"refusing to overwrite existing artifact: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    intent = path.with_name(path.name + ".intent")
    try:
        fd = os.open(intent, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise IngestionError("result intent already exists; reconcile without retry") from error
    with os.fdopen(fd, "wb") as marker:
        marker.write(b"dispatcher-intent-v1\n")
        marker.flush()
        os.fsync(marker.fileno())
    dir_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
    # Keep the intent on success or failure: deleting it would reopen the crash gap.
    if os.path.lexists(path):
        raise IngestionError(f"refusing to overwrite existing artifact: {path}")


def dispatch(
    adapter: SourceAdapter,
    *,
    table_path: Path = DEFAULT_TABLE,
    output_dir: Path,
    artifact_path: Path,
    lineage_path: Path = DEFAULT_LINEAGE,
    evidence_dir: Path = DEFAULT_EVIDENCE_DIR,
    max_retries: int = 2,
    max_candidates: int = 16,
    retry_delay_seconds: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """Run an adapter and hand off per-candidate results in a new JSON artifact."""
    if isinstance(max_retries, bool) or not isinstance(max_retries, int):
        raise ValueError("max_retries must be an integer")
    if not 0 <= max_retries <= MAX_RETRIES:
        raise ValueError(f"max_retries must be between 0 and {MAX_RETRIES}")
    if not 0 <= retry_delay_seconds <= MAX_RETRY_DELAY_SECONDS:
        raise ValueError(
            f"retry_delay_seconds must be between 0 and {MAX_RETRY_DELAY_SECONDS}"
        )

    if type(max_candidates) is not int or not 1 <= max_candidates <= MAX_CANDIDATES:
        raise ValueError(f"max_candidates must be between 1 and {MAX_CANDIDATES}")
    _reserve_result(artifact_path)
    requests = list(islice(adapter.candidates(), max_candidates + 1))
    if len(requests) > max_candidates:
        raise IngestionError("candidate budget exceeded; no source was fetched")
    if any(not isinstance(request, CandidateRequest) for request in requests):
        raise TypeError("source adapter candidates must be CandidateRequest instances")

    entries = []
    seen: dict[tuple[str, str], int] = {}
    for request in requests:
        code = request.code.strip()
        period = request.period.strip()
        key = (code, period)
        if key in seen:
            entries.append(
                {
                    "code": code,
                    "period": period,
                    "status": "duplicate",
                    "duplicate_of": seen[key],
                }
            )
            continue

        entry = {"code": code, "period": period}
        seen[key] = len(entries)
        output_name = hashlib.sha256(f"{code}\0{period}".encode("utf-8")).hexdigest()
        try:
            result = _ingest_with_retries(
                request,
                adapter=adapter,
                table_path=table_path,
                output_path=output_dir / f"{output_name}.csv",
                lineage_path=lineage_path,
                evidence_dir=evidence_dir,
                max_retries=max_retries,
                retry_delay_seconds=retry_delay_seconds,
                sleep=sleep,
            )
        except (IngestionError, urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            entry.update({"status": "blocked", "error": str(error)})
        else:
            entry.update({"status": "ingested", "result": result})
        entries.append(entry)

    if not entries:
        status = "blocked"
        entries.append({"status": "blocked", "error": "source adapter returned no candidates"})
    else:
        blocked = sum(entry["status"] == "blocked" for entry in entries)
        ingested = sum(entry["status"] == "ingested" for entry in entries)
        status = "blocked" if blocked and not ingested else "partial" if blocked else "completed"

    report = {
        "status": status,
        "adapter": type(adapter).__name__,
        "entries": entries,
    }
    _write_artifact(artifact_path, report)
    return report
