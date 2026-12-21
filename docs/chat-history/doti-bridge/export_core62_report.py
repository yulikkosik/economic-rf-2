#!/usr/bin/env python3
"""Export only the safe, typed summary of the local #62 fixture. No filesystem sharing."""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent / "pg18-local" / "check-core62-local"
GATE_OK = "PASS stale/expired denied, current admitted, duplicate denied"
RECEIPT_OK = "PASS one receipt persisted across two local PostgreSQL processes, no network"
PUBLIC_FIXTURES = [
    "f40744218cb25fdf6270a92ff184ca0343844e96",
    "4f0a4b5767518ee8d053c5d576da11962b9df74e",
]

def export_result(output: str, code: int, at: dt.datetime) -> dict:
    if code != 0 or len(output) > 768:
        raise ValueError("local tests did not produce a shareable result")
    lines = output.splitlines()
    if len(lines) != 5 or lines[0] != "JavaScript checks: 48" or lines[3:] != [GATE_OK, RECEIPT_OK]:
        raise ValueError("unexpected test output")
    def version(line: str, label: str) -> str:
        m = re.fullmatch(re.escape(label) + r" \(PostgreSQL\) (18\.[0-9]{1,2})(?: \(Debian [0-9A-Za-z.+-]{1,60}\))?", line)
        if not m:
            raise ValueError("unsupported PostgreSQL version or output")
        return m.group(1)
    postgres = version(lines[1], "postgres")
    if postgres != version(lines[2], "psql"):
        raise ValueError("version mismatch")
    return {
        "schema": "doti-bridge/v1",
        "artifact": "core62-local-test-summary",
        "verified_at_utc": at.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),
        "postgresql_version": postgres,
        "javascript_passed": 48,
        "test_database": "disposable-local-single-user",
        "results": {"stale_denied": True, "expired_denied": True, "current_admitted": True,
                    "duplicate_denied": True, "receipt_persisted": True},
        "public_fixture_commits": PUBLIC_FIXTURES,
        "production_ready": False,
        "release_scope": "synthetic-test-summary-only",
    }

def self_test() -> None:
    good = "\n".join(["JavaScript checks: 48", "postgres (PostgreSQL) 18.7 (Debian 18.7-1.pgdg13+5)",
                      "psql (PostgreSQL) 18.7 (Debian 18.7-1.pgdg13+5)", GATE_OK, RECEIPT_OK]) + "\n"
    at = dt.datetime(2026, 12, 21, 20, 29, tzinfo=dt.timezone.utc)
    assert export_result(good, 0, at)["postgresql_version"] == "18.7"
    cases = [(good,1),(good+"extra line\n",0),(good.replace("48","47",1),0),
             (good.replace("psql (PostgreSQL) 18.7","psql (PostgreSQL) 18.6"),0),
             (good.replace(GATE_OK,"unrecognized status"),0),(good*10,0),
             (good.replace("psql","/some/path/psql"),0),(good.replace(RECEIPT_OK,""),0)]
    for raw, code in cases:
        try:
            export_result(raw, code, at)
        except ValueError:
            pass
        else:
            raise AssertionError("unapproved output accepted")
    print("9 bridge checks passed", file=sys.stderr)

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()
    if args.self_test:
        self_test()
        return 0
    try:
        if not RUNNER.is_file() or RUNNER.resolve() != RUNNER:
            raise ValueError("expected local runner is unavailable")
        run = subprocess.run([str(RUNNER)], cwd=HERE, capture_output=True, text=True, timeout=30, check=False)
        if run.stderr:
            raise ValueError("local runner reported a warning")
        report = export_result(run.stdout, run.returncode, dt.datetime.now(dt.timezone.utc))
    except (OSError, ValueError, subprocess.SubprocessError):
        print("No artifact produced; review the local run.", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
