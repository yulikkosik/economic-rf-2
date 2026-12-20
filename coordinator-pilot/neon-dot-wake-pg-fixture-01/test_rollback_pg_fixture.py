"""Rollback-only native PG18.7 rehearsal; never touches Neon or sends."""
import importlib.util
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("pgtools", HERE / "test_native_pg_fixture.py")
pg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pg)
IMAGE = "postgres:18.7@sha256:5bf055c7e002b432aea71501b03b09c53097f68e4456a87529efb48637fae579"
CHECK = """
SELECT pg_backend_pid() || ':' || (SELECT count(*) FROM pg_roles
  WHERE rolname IN ('dwf_claim_api','dwf_receipt_api')) || ':' ||
  (SELECT count(*) FROM pg_namespace WHERE nspname='dwf') || ':' ||
  (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='dwf') || ':' ||
  (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='dwf');
"""


def empty(db):
    pid, *counts = pg.run_sql(db, CHECK).split(":")
    assert pid.isdecimal() and counts == ["0"] * 4
    return pid


def rollback_case(db):
    assert pg.dock("inspect", "--format", "{{.HostConfig.NetworkMode}}", db) == "none"
    for _ in range(30):
        p = subprocess.run(["docker", "exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                           capture_output=True, timeout=5)
        if not p.returncode:
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("disposable database not ready")
    assert pg.run_sql(db, "SHOW server_version;").startswith("18.7")
    before = empty(db)
    fixture = (HERE / "claim_fixture.sql").read_text(encoding="utf-8")
    # Workflow pins the unmodified Git blob. This harness omits only the final
    # COMMIT so DDL, first successful call and error remain one transaction.
    assert fixture.endswith("\nCOMMIT;\n") and fixture.count("\nCOMMIT;") == 1
    in_transaction = fixture.removesuffix("COMMIT;\n")
    attempt = r"""
SELECT 'attempt_pid:' || pg_backend_pid();
SET LOCAL ROLE dwf_claim_api;
SELECT dwf.try_claim('dot','DOT-ROLLBACK-01',1,repeat('a',40),repeat('b',64),
       'rollback-fixture','00000000-0000-4000-8000-000000000001'::uuid);
RESET ROLE;
SELECT 'visible_inside:' || count(*) FROM dwf.claims WHERE task_id='DOT-ROLLBACK-01';
\set ON_ERROR_STOP off
SELECT 1 / 0;
\set injected_state :SQLSTATE
\set ON_ERROR_STOP on
ROLLBACK;
SELECT 'sqlstate:' || :'injected_state';
SELECT 'explicit_rollback_completed';
"""
    result = subprocess.run(pg.argv(db, "postgres", "rollback-fixture"), input=in_transaction + attempt,
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0 and "22012" in result.stderr, "expected one injected division error"
    lines = result.stdout.splitlines()
    assert len(lines) == 5 and lines[0].startswith("attempt_pid:")
    pid = lines[0].removeprefix("attempt_pid:")
    assert pid.isdecimal() and pid != before
    assert lines[1:] == ["claimed_fixture_only", "visible_inside:1", "sqlstate:22012",
                         "explicit_rollback_completed"]
    print("PASS PG18.7 exact DDL (only terminal COMMIT withheld), one successful role claim visible inside transaction, injected 22012 then explicit ROLLBACK", flush=True)
    after = empty(db)
    assert after not in (before, pid), "residue observer must be a distinct PostgreSQL backend"
    print("PASS fresh distinct PostgreSQL backend confirms catalog roles/schema/relations/functions counts 0:0:0:0; no residue; sent=false", flush=True)


if __name__ == "__main__":
    result = subprocess.run(["docker", "run", "--detach", "--network", "none",
                             "-e", "POSTGRES_HOST_AUTH_METHOD=trust", IMAGE],
                            text=True, stdout=subprocess.PIPE, check=True, timeout=90)
    container = result.stdout.strip()
    try:
        rollback_case(container)
    finally:
        pg.dock("rm", "-fv", container)
