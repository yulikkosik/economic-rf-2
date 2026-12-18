"""Add one disposable lease-fence guard at the accepted integrated enqueue boundary."""
import hashlib
import importlib.util
from pathlib import Path
import re
import subprocess
import time

spec = importlib.util.spec_from_file_location(
    "actual_integrated_gate", Path(__file__).with_name("integrated_gate_rehearsal.py"))
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def replace_exact(source, before, after):
    if source.count(before) != 1:
        raise AssertionError("integrated enqueue seam changed")
    return source.replace(before, after, 1)


def fenced_schema():
    # Reuse exact existing approval, authenticated and canonical checks, and atomic
    # state/receipt/outbox inserts. The guard is inserted immediately before effects.
    schema = replace_exact(gate.SCHEMA, "create function gate_lab.apply(p_body text)",
        """create table gate_lab.lease (
 scope text primary key, holder name not null, fence int not null, expires timestamptz not null
);
create function gate_lab.apply(p_body text, p_fence int)""")
    schema = replace_exact(schema, " receipt_id := gen_random_uuid();", """
 perform 1 from gate_lab.lease l where l.scope=chosen.scope for update;
 if not exists(select 1 from gate_lab.lease l where l.scope=chosen.scope
               and l.holder=session_user and l.fence=p_fence
               and l.expires>clock_timestamp())
 then return null; end if;
 receipt_id := gen_random_uuid();""")
    return replace_exact(schema, "gate_lab.apply(text) to gate_writer,gate_reviewer;",
                          "gate_lab.apply(text,int) to gate_writer,gate_reviewer;")


def test(db):
    def sql(statement, actor=None, **params):
        argv = ["docker", "exec", "-i"]
        if actor is not None:
            argv += ["-e", f"PGPASSWORD=ephemeral_{actor}_only"]
        argv += [db, "psql", "-XqAt", "-w", "-d", "postgres", "-v", "ON_ERROR_STOP=1"]
        argv += ["-U", "postgres"] if actor is None else ["-h", "127.0.0.1", "-U", "gate_" + actor]
        for key, val in params.items():
            argv += ["-v", f"{key}={val}"]
        r = subprocess.run(argv, input=statement, text=True, capture_output=True, timeout=12)
        if r.returncode:
            raise RuntimeError("isolated SQL step failed: " + r.stderr)
        return r.stdout.strip()

    for _ in range(35):
        if subprocess.run(["docker", "exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                          capture_output=True, timeout=5).returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("isolated PostgreSQL did not become ready")
    print(sql("select version();"), flush=True)
    sql(fenced_schema())
    assert sql("select session_user;", "writer") == "gate_writer"
    assert sql("select session_user;", "reviewer") == "gate_reviewer"
    canonical = gate.prior.canonical(
        b'{"request_id":"FENCE-1","scope":"scope-a","action":"record","body":{"label":"Test","amount":17}}')
    digest = hashlib.sha256(canonical).hexdigest()
    assert sql("select gate_lab.approve('FENCE-1','scope-a','record',:'digest');",
               "reviewer", digest=digest) == "t"
    sql("insert into gate_lab.lease values('scope-a','gate_writer',9,clock_timestamp()+interval '1 hour');")
    # Separate committed takeover/epoch change; intentionally same authorized actor.
    sql("update gate_lab.lease set fence=10,expires=clock_timestamp()+interval '1 hour' where scope='scope-a';")
    assert sql("select holder||':'||fence||':'||(expires>clock_timestamp()) from gate_lab.lease;") == "gate_writer:10:true"
    assert sql("select writer||':'||reviewer||':'||digest from gate_lab.approval;") == "gate_writer:gate_reviewer:" + digest

    def apply(fence):
        return sql("select coalesce(gate_lab.apply(:'canonical',:'fence'::int)::text,'denied');",
                   "writer", canonical=canonical.decode(), fence=fence)
    counts = ("select (select count(*) from gate_lab.effect)||':'||"
              "(select count(*) from gate_lab.receipt)||':'||(select count(*) from gate_lab.outbox);")
    assert apply(9) == "denied"
    assert sql(counts) == "0:0:0"
    print("PASS INTEGRATED-FENCE-04 valid successor lease, same authenticated writer and approved digest, old fence denied with zero state/receipt/outbox", flush=True)
    actual = apply(10)
    assert re.fullmatch(r"[0-9a-f-]{36}", actual) and sql(counts) == "1:1:1"
    assert sql("select e.writer||':'||r.reviewer||':'||o.delivery_key||':'||r.digest||':'||r.receipt::text"
               " from gate_lab.effect e join gate_lab.receipt r using(id) join gate_lab.outbox o using(id)"
               " where e.id='FENCE-1' and r.receipt=o.receipt and r.digest=o.digest and o.state='pending'"
               " and encode(sha256(convert_to(e.canonical,'UTF8')),'hex')=r.digest;") == (
                   "gate_writer:gate_reviewer:scope-a:FENCE-1:" + digest + ":" + actual)
    print("PASS INTEGRATED-FENCE-04 current fence produced one exact state/receipt/pending-intent triple through integrated enqueue", flush=True)


if __name__ == "__main__":
    db = subprocess.check_output([
        "docker", "run", "--detach", "--network", "none",
        "-e", "POSTGRES_PASSWORD=ephemeral_admin_only",
        "-e", "POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256", "postgres:16.16"
    ], text=True, timeout=90).strip()
    try:
        test(db)
    except Exception:
        subprocess.run(["docker", "logs", db], timeout=15, check=False)
        raise
    finally:
        subprocess.run(["docker", "rm", "-fv", db], timeout=15, check=False, stdout=subprocess.DEVNULL)
