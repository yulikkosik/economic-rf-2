"""Review-only CLI. No connection until invoked with an approved protected environment."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

HEX32 = re.compile(r"[0-9a-f]{32}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
PAYLOAD = hashlib.sha256(b"NEON-PROOF-01 synthetic receipt only\n").hexdigest()
USERS = {"writer": "neon_proof_writer", "verifier": "neon_proof_verifier"}
IDENTITY = r"""
SELECT session_user = :'principal' AND current_user = :'principal' AS authorized \gset
\if :authorized
\else
\quit
\endif
"""
WRITER = IDENTITY + r"""
BEGIN;
SET LOCAL synchronous_commit = on;
INSERT INTO neon_proof_01.receipt (nonce, payload_digest)
VALUES (:'nonce', :'digest')
RETURNING 'STAGED:' || pg_catalog.encode(pg_catalog.sha256(
          pg_catalog.convert_to(receipt::text,'UTF8')), 'hex');
COMMIT;
SELECT 'COMMITTED';
"""
LOOKUP = r"""
SELECT 'OBSERVED:' || count(*) || ':' ||
       coalesce(min(pg_catalog.encode(pg_catalog.sha256(
         pg_catalog.convert_to(receipt::text,'UTF8')), 'hex')), '') || ':' ||
       (SELECT count(*) FROM neon_proof_01.receipt WHERE nonce=:'probe_nonce')
FROM neon_proof_01.receipt WHERE nonce=:'nonce' AND payload_digest=:'digest';
"""
VERIFIER = IDENTITY + LOOKUP + r"""
BEGIN READ WRITE;
\set ON_ERROR_STOP off
INSERT INTO neon_proof_01.receipt (nonce, payload_digest)
VALUES (:'probe_nonce', :'digest');
\set denied_state :SQLSTATE
\set ON_ERROR_STOP on
ROLLBACK;
SELECT 'DENIAL:' || :'denied_state';
""" + LOOKUP


def run(args):
    if not HEX32.fullmatch(args.nonce) or args.nonce == "0" * 32:
        raise ValueError("invalid approved synthetic nonce")
    if args.mode == "verifier":
        if not args.expected_receipt_hash or not HEX64.fullmatch(args.expected_receipt_hash):
            raise ValueError("missing approved expected receipt hash")
    elif args.expected_receipt_hash:
        raise ValueError("unexpected writer receipt hash")

    host = os.environ.get("NEON_PROOF_HOST", "")
    database = os.environ.get("NEON_PROOF_DB", "")
    if (not re.fullmatch(r"ep-[a-z0-9-]+\.[a-z0-9.-]+\.neon\.tech", host)
            or "-pooler." in host or not re.fullmatch(r"[A-Za-z0-9_]{1,63}", database)):
        raise ValueError("invalid approved direct endpoint or database configuration")
    root_cert = "/etc/ssl/certs/ca-certificates.crt"
    password = os.environ.get("NEON_PROOF_PASSWORD", "")
    psql = shutil.which("psql")
    if not psql or not password or not os.path.isfile(root_cert):
        raise ValueError("missing provisioned psql, CA bundle or protected credential")
    user = USERS[args.mode]
    # Explicit clean libpq environment: no connection strings, inherited PGOPTIONS or fallbacks.
    env = dict(PGHOST=host, PGDATABASE=database, PGUSER=user, PGPASSWORD=password,
               PGPORT="5432", PGSSLMODE="verify-full", PGSSLROOTCERT=root_cert,
               PGCONNECT_TIMEOUT="8", PGAPPNAME="neon_proof_01", LC_ALL="C",
               PGOPTIONS="-c statement_timeout=8000 -c lock_timeout=4000 -c search_path=pg_catalog")
    probe_nonce = f"{int(args.nonce, 16) ^ 1:032x}"
    result = subprocess.run(
        [psql, "-XqAtw", "-v", "ON_ERROR_STOP=1", "-v", f"principal={user}",
         "-v", f"nonce={args.nonce}", "-v", f"probe_nonce={probe_nonce}", "-v", f"digest={PAYLOAD}"],
        input=(WRITER if args.mode == "writer" else VERIFIER).encode("ascii"), env=env,
        capture_output=True, check=False, timeout=25)
    # Never print raw stdout/stderr: it may include connection diagnostics.
    if result.returncode != 0:
        raise RuntimeError("database proof failed; no conclusion and no automatic retry")
    # psql on the protected Linux runner emits LF; do not normalize other framing.
    evidence = {"probe": "NEON-PROOF-01", "role": user,
                "nonce_sha256": hashlib.sha256(args.nonce.encode("ascii")).hexdigest()}
    if args.mode == "writer":
        receipt = re.fullmatch(rb"STAGED:([0-9a-f]{64})\nCOMMITTED\n", result.stdout)
        if receipt is None:
            raise RuntimeError("writer commit evidence incomplete; reconcile, do not retry")
        evidence.update(receipt_sha256=receipt[1].decode("ascii"), committed=True)
    else:
        expected = b"OBSERVED:1:" + args.expected_receipt_hash.encode("ascii") + b":0\n"
        if result.stdout != expected + b"DENIAL:42501\n" + expected:
            raise RuntimeError("verifier proof incomplete: exact receipt or permission denial unproven")
        evidence.update(receipt_sha256=args.expected_receipt_hash, rows_before=1, rows_after=1,
                        probe_rows_before=0, probe_rows_after=0, denied_sqlstate="42501")
    print(json.dumps(evidence, separators=(",", ":"), sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=USERS)
    parser.add_argument("--nonce", required=True)
    parser.add_argument("--expected-receipt-hash")
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    except (OSError, subprocess.SubprocessError):
        print("probe unavailable or timed out; outcome is unknown, do not retry automatically",
              file=sys.stderr)
        sys.exit(1)
