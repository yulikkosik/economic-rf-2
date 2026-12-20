"""Validate self-contained synthetic two-run metadata. No network and no runner attestation."""
import argparse
import json
import re
import sys
from pathlib import Path

MAX_BYTES = 4096
SHARED = {"run_id", "conclusion", "source_sha", "backend", "nonce_sha256", "receipt_sha256"}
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


def validate(writer, verifier):
    require(type(writer) is dict and set(writer) == SHARED | {"role", "committed"}, "writer_schema")
    require(type(verifier) is dict and
            set(verifier) == SHARED | {"role", "denied_sqlstate", "rows_before", "rows_after",
                                       "probe_rows_before", "probe_rows_after"}, "verifier_schema")
    require(writer["role"] == "neon_proof_writer" and verifier["role"] == "neon_proof_verifier", "roles")
    require(writer["conclusion"] == "success" and writer["committed"] is True, "writer_not_committed")
    require(verifier["conclusion"] == "success", "verifier_not_successful")
    for row in (writer, verifier):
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
    args = cli.parse_args()
    try:
        validate(read(args.writer), read(args.verifier))
    except (OSError, ValueError, RecursionError):
        print('{"result":"denied","runtime_verified":false}', file=sys.stderr)
        return 2
    print('{"result":"synthetic_metadata_consistent","runtime_verified":false}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
