"""Committed DOT-WAKE unknown hold across one clean offline PG18.7 restart."""
import importlib.util
import json
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("base", HERE / "test_native_pg_fixture.py")
pg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pg)
IMAGE = "postgres:18.7@sha256:5bf055c7e002b432aea71501b03b09c53097f68e4456a87529efb48637fae579"
CHECK = "SELECT count(*)||':'||min(state)||':'||coalesce(min(receipt_id),'none')||':'||min(claim_id::text) FROM dwf.claims;"


def ready(db):
    for _ in range(32):
        p = subprocess.run(["docker", "exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                           capture_output=True, timeout=5)
        if not p.returncode:
            return
        time.sleep(0.5)
    raise RuntimeError("isolated PostgreSQL readiness timed out")


def start_state(db):
    pid, mount_json = pg.dock("inspect", "--format", "{{.State.Pid}}|{{json .Mounts}}", db).split("|", 1)
    mounts = json.loads(mount_json)
    assert any(x["Type"] == "volume" and x["Destination"] == "/var/lib/postgresql" and x["Name"] for x in mounts)
    assert pid.isdecimal() and int(pid) > 0
    sql = ("SELECT system_identifier::text||':'||extract(epoch from pg_postmaster_start_time())::text"
           " FROM pg_control_system();")
    system, started = pg.run_sql(db, sql).split(":", 1)
    assert system.isdecimal()
    return pid, mounts, system, started


def test(db):
    assert pg.dock("inspect", "--format", "{{.HostConfig.NetworkMode}}", db) == "none"
    ready(db)
    assert pg.run_sql(db, "SHOW server_version;").startswith("18.7")
    pg.run_sql(db, (HERE / "claim_fixture.sql").read_text(encoding="utf-8"))
    pg.run_sql(db, """
        CREATE ROLE fixture_claim_a LOGIN IN ROLE dwf_claim_api;
        CREATE ROLE fixture_claim_b LOGIN IN ROLE dwf_claim_api;
        CREATE ROLE fixture_receipt LOGIN IN ROLE dwf_receipt_api;
    """)
    assert pg.run_sql(db, "SELECT session_user; " + pg.claim(pg.A), "fixture_claim_a") == (
        "fixture_claim_a\nclaimed_fixture_only")
    assert pg.run_sql(db, f"SELECT dwf.mark_unknown('{pg.A}'::uuid);", "fixture_claim_a") == "marked_fixture_unknown"
    assert pg.run_sql(db, CHECK) == "1:outcome_unknown:none:" + pg.A
    prior = start_state(db)

    assert pg.dock("stop", "-t", "10", db) == db
    assert pg.dock("inspect", "--format", "{{.State.Status}}:{{.State.ExitCode}}", db) == "exited:0"
    assert pg.dock("start", db) == db
    ready(db)
    now = start_state(db)
    assert now[0] != prior[0] and now[1:3] == prior[1:3] and now[3] != prior[3]
    print("PASS PG18.7 clean stop/start: same disposable volume and DB system identity, changed host PID and postmaster start; network none", flush=True)

    assert pg.run_sql(db, CHECK) == "1:outcome_unknown:none:" + pg.A
    assert pg.run_sql(db, "SELECT session_user; " + pg.claim(pg.B), "fixture_claim_b") == (
        "fixture_claim_b\nhold_outcome_unknown")
    assert pg.run_sql(db, CHECK) == "1:outcome_unknown:none:" + pg.A
    print("PASS committed unknown claim survived restart; fresh different test login held, one original row and no resend", flush=True)

    assert pg.run_sql(db, pg.reconcile(receipt="bad"), "fixture_receipt") == "receipt_mismatch"
    assert pg.run_sql(db, CHECK) == "1:outcome_unknown:none:" + pg.A
    assert pg.run_sql(db, pg.reconcile(), "fixture_receipt") == "reconciled_mock_only"
    assert pg.run_sql(db, pg.reconcile(), "fixture_receipt") == "already_reconciled"
    assert pg.run_sql(db, pg.claim(pg.B), "fixture_claim_b") == "hold_reconciled"
    assert pg.run_sql(db, CHECK) == "1:reconciled:MOCK-exact:" + pg.A
    print("PASS separate verifier reconciled exact mock once, exact replay read-only, independent readback one original row; sent=false", flush=True)


if __name__ == "__main__":
    result = subprocess.run(["docker", "run", "--detach", "--network", "none",
                             "-e", "POSTGRES_HOST_AUTH_METHOD=trust", IMAGE],
                            text=True, stdout=subprocess.PIPE, check=True, timeout=90)
    container = result.stdout.strip()
    try:
        test(container)
    finally:
        pg.dock("rm", "-fv", container)
