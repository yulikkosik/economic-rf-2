"""Validate self-contained synthetic two-run metadata. No network and no runner attestation."""
import argparse
import json
import re
import sys
from pathlib import Path

MAX_BYTES = 4096
TARGET_IDS = ("neon_project_id", "neon_branch_id", "neon_database_id")
SHARED = {"run_id", "conclusion", "source_sha", "backend", "nonce_sha256", "receipt_sha256"} | set(TARGET_IDS)
REVIEWED_SOURCE = "6380ed8393bd31b981fa17051c931941bf249c5a"


def unique(items):
    obj = {}
    for k, v in items:
        if k in obj:
            raise ValueError("duplicate field")
        obj[k] = v
    return obj


def read(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("invalid record size")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(writer, verifier, expected_target):
    require(type(expected_target) is dict and set(expected_target) == set(TARGET_IDS), "expected_target_schema")
    for field in TARGET_IDS:
        value = expected_target[field]
        require(type(value) is str and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,127}", value),
                "expected_target_format")
    require(type(writer) is dict and set(writer) == SHARED | {"role", "committed"}, "writer_schema")
    require(type(verifier) is dict and
            set(verifier) == SHARED | {"role", "denied_sqlstate", "rows_before", "rows_after",
                                       "probe_rows_before", "probe_rows_after"}, "verifier_schema")
    require(writer["role"] == "neon_proof_writer" and verifier["role"] == "neon_proof_verifier", "roles")
    require(writer["conclusion"] == "success" and writer["committed"] is True, "writer_not_committed")
    require(verifier["conclusion"] == "success", "verifier_not_successful")
    for row in (writer, verifier):
        for field in TARGET_IDS:
            require(row[field] == expected_target[field], field + "_unexpected_target")
        for field, pattern in {
            "run_id": r"[1-9][0-9]{0,19}", "source_sha": r"[a-f0-9]{40}",
            "backend": r"[a-z0-9][a-z0-9_-]{0,63}", "nonce_sha256": r"[a-f0-9]{64}",
            "receipt_sha256": r"[a-f0-9]{64}",
        }.items():
            value = row[field]
            require(type(value) is str and re.fullmatch(pattern, value), "field_format")
    require(writer["run_id"] != verifier["run_id"], "same_run")
    for field in ("source_sha", "backend", "nonce_sha256", "receipt_sha256"):
        require(writer[field] == verifier[field], field + "_mismatch")
    require(writer["source_sha"] == REVIEWED_SOURCE, "unreviewed_source")
    require(verifier["denied_sqlstate"] == "42501", "permission_denial_unproven")
    for field, expected in {"rows_before": 1, "rows_after": 1,
                            "probe_rows_before": 0, "probe_rows_after": 0}.items():
        require(type(verifier[field]) is int and verifier[field] == expected, "row_counts")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("writer")
    cli.add_argument("verifier")
    cli.add_argument("--expected-target", required=True,
                     help="Independent reviewed JSON: neon_project_id, neon_branch_id, neon_database_id")
    args = cli.parse_args()
    try:
        validate(read(args.writer), read(args.verifier), read(args.expected_target))
    except (OSError, ValueError, RecursionError):
        print('{"result":"denied","runtime_verified":false}', file=sys.stderr)
        return 2
    print('{"result":"synthetic_metadata_consistent","runtime_verified":false}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
