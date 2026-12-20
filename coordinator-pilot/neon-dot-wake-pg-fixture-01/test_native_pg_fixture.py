"""Native, disposable PostgreSQL exercise of exact SQL; no project DB or sender."""
from pathlib import Path
import re
import subprocess
import time

IMAGE = "docker.io/library/postgres:18.7"
HERE = Path(__file__).resolve().parent
A = "00000000-0000-4000-8000-000000000001"
B = "00000000-0000-4000-8000-000000000002"
TASK = "DOT-FIXTURE-01"
OCC = "fixture-occurrence"


def dock(*args, **kw):
    return subprocess.run(["docker", *args], text=True, capture_output=True, check=True, timeout=20, **kw).stdout.strip()


def argv(db, actor, app):
    return ["docker", "exec", "-i", "-e", "PGAPPNAME=" + app, db, "psql", "-XqAt",
            "-U", actor, "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose"]


def run_sql(db, sql, actor="postgres", app="probe", expect_denied=False):
    p = subprocess.run(argv(db, actor, app), input=sql, capture_output=True, text=True, timeout=20)
    if expect_denied:
        assert p.returncode != 0 and "42501" in p.stderr and not p.stdout, "not an actual 42501 denial"
        return ""
    if p.returncode:
        raise RuntimeError(p.stderr)
    return p.stdout.strip()


def wait(db, query):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if run_sql(db, query) == "t":
            return
        time.sleep(0.08)
    raise RuntimeError("required concurrent session boundary not observable")


def claim(handle, rev="a", digest="b"):
    return (f"SELECT dwf.try_claim('dot','{TASK}',1,repeat('{rev}',40),repeat('{digest}',64),"
            f"'{OCC}','{handle}'::uuid);")


def reconcile(body="DOT-WAKE " + TASK, receipt="MOCK-exact", digest="b"):
    return (f"SELECT dwf.reconcile_mock('dot','{TASK}',1,repeat('a',40),repeat('{digest}',64),"
            f"'{OCC}','{A}'::uuid,'yulikkosik/economic-rf-2',63,'{body}','{receipt}');")


def begin_process(db, actor, app, sql):
    p = subprocess.Popen(argv(db, actor, app), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    p.stdin.write(sql)
    p.stdin.close()
    p.stdin = None
    return p


def finish(p):
    out, err = p.communicate(timeout=20)
    if p.returncode:
        raise RuntimeError(err)
    return out.strip()


def test(db):
    assert dock("inspect", "--format", "{{.HostConfig.NetworkMode}}", db) == "none"
    for _ in range(32):
        p = subprocess.run(["docker", "exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                           capture_output=True, timeout=5)
        if not p.returncode:
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("disposable database not ready")
    assert run_sql(db, "SHOW server_version;").startswith("18.7")
    run_sql(db, (HERE / "claim_fixture.sql").read_text(encoding="utf-8"))
    run_sql(db, """
        CREATE ROLE fixture_claim_a LOGIN IN ROLE dwf_claim_api;
        CREATE ROLE fixture_claim_b LOGIN IN ROLE dwf_claim_api;
        CREATE ROLE fixture_receipt LOGIN IN ROLE dwf_receipt_api;
    """)
    print("PASS exact SQL created in PostgreSQL 18.7; isolated network none and distinct test logins", flush=True)

    processes = []
    try:
        winner = begin_process(db, "fixture_claim_a", "wake-claim-a",
                               "BEGIN; SELECT session_user; " + claim(A) + " SELECT pg_sleep(12); COMMIT;")
        processes.append(winner)
        wait(db, """SELECT EXISTS(SELECT 1 FROM pg_stat_activity
                    WHERE application_name='wake-claim-a' AND wait_event='PgSleep');""")
        loser = begin_process(db, "fixture_claim_b", "wake-claim-b", "SELECT session_user; " + claim(B))
        processes.append(loser)
        wait(db, """SELECT EXISTS(SELECT 1 FROM pg_stat_activity a, pg_stat_activity b
                    WHERE a.application_name='wake-claim-a' AND b.application_name='wake-claim-b'
                    AND a.pid<>b.pid AND b.wait_event_type='Lock'
                    AND a.pid=ANY(pg_blocking_pids(b.pid)));""")
        assert finish(winner) == "fixture_claim_a\nclaimed_fixture_only"
        assert finish(loser) == "fixture_claim_b\nhold_claimed"
    finally:
        for p in processes:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=5)
    check = "SELECT count(*)||':'||min(state)||':'||coalesce(min(receipt_id),'none') FROM dwf.claims;"
    assert run_sql(db, check) == "1:claimed:none"
    print("PASS real distinct PostgreSQL sessions, lock observed against first uncommitted claimant; one winner, one hold", flush=True)

    actor = "fixture_claim_b"
    assert run_sql(db, claim(B, "c"), actor) == "binding_conflict"
    assert run_sql(db, claim(B, "a", "c"), actor) == "binding_conflict"
    run_sql(db, "UPDATE dwf.claims SET state='outcome_unknown';", actor, expect_denied=True)
    run_sql(db, reconcile(), actor, expect_denied=True)
    assert run_sql(db, f"SELECT dwf.mark_unknown('{A}'::uuid);", actor) == "marked_fixture_unknown"
    assert run_sql(db, claim(B), actor) == "hold_outcome_unknown"
    assert run_sql(db, check) == "1:outcome_unknown:none"
    print("PASS changed revision/digest blocked; fresh claimant after unknown outcome held without new row", flush=True)

    actor = "fixture_receipt"
    assert run_sql(db, "SELECT session_user;", actor) == actor
    run_sql(db, claim(B), actor, expect_denied=True)
    run_sql(db, "DELETE FROM dwf.claims;", actor, expect_denied=True)
    assert run_sql(db, reconcile("DOT-WAKE DOT-WRONG"), actor) == "receipt_mismatch"
    assert run_sql(db, reconcile(digest="c"), actor) == "receipt_mismatch"
    assert run_sql(db, check) == "1:outcome_unknown:none"
    assert run_sql(db, reconcile(), actor) == "reconciled_mock_only"
    assert run_sql(db, reconcile(), actor) == "already_reconciled"
    assert run_sql(db, reconcile(receipt="MOCK-other"), actor) == "receipt_mismatch"
    assert run_sql(db, claim(B), "fixture_claim_b") == "hold_reconciled"
    assert run_sql(db, check) == "1:reconciled:MOCK-exact"
    print("PASS direct DML/cross-role RPC denied with 42501; mismatched receipt held, original exact mock persistent once; sent=false", flush=True)


if __name__ == "__main__":
    subprocess.run(["docker", "pull", IMAGE], text=True, check=True, timeout=90)
    digests = dock("image", "inspect", "--format", "{{range .RepoDigests}}{{println .}}{{end}}", IMAGE)
    approved = [line for line in digests.splitlines()
                if re.fullmatch(r"(?:docker\.io/library/)?postgres@sha256:[a-f0-9]{64}", line)]
    assert len(approved) == 1, "official image digest missing or ambiguous"
    print("PASS resolved official PostgreSQL 18.7 image " + approved[0], flush=True)
    result = subprocess.run(["docker", "run", "--pull=never", "--detach", "--network", "none",
                             "-e", "POSTGRES_HOST_AUTH_METHOD=trust", approved[0]],
                            text=True, stdout=subprocess.PIPE, check=True, timeout=90)
    db = result.stdout.strip()
    try:
        test(db)
    finally:
        dock("rm", "-fv", db)
