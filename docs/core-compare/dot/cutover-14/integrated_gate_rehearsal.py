"""Compose actual test logins, canonical review binding, and atomic enqueue once."""
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import time

spec = importlib.util.spec_from_file_location(
    "pinned_candidate_canon", Path(__file__).with_name("canon_binding_rehearsal.py"))
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)

SCHEMA = """
set password_encryption='scram-sha-256';
create role gate_writer login nosuperuser nobypassrls password 'ephemeral_writer_only';
create role gate_reviewer login nosuperuser nobypassrls password 'ephemeral_reviewer_only';
create schema gate_lab authorization postgres;
revoke all on schema gate_lab from public;
grant usage on schema gate_lab to gate_writer,gate_reviewer;
create table gate_lab.approval (
 id text primary key, writer name not null, reviewer name not null, scope text not null,
 action text not null, digest text not null, check (writer<>reviewer)
);
create table gate_lab.effect(id text primary key, writer name not null, canonical text not null);
create table gate_lab.receipt (
 id text primary key, receipt uuid not null, writer name not null, reviewer name not null, digest text not null
);
create table gate_lab.outbox (
 id text primary key, delivery_key text unique not null, receipt uuid not null,
 digest text not null, state text not null check(state in ('pending','delivered')),
 receiver_receipt uuid, check ((state='pending')=(receiver_receipt is null))
);
create function gate_lab.approve(p_id text,p_scope text,p_action text,p_digest text)
 returns boolean language plpgsql security definer set search_path=pg_catalog,gate_lab,pg_temp as $$
begin
 if session_user <> 'gate_reviewer' then return false; end if;
 insert into gate_lab.approval values(p_id,'gate_writer',session_user,p_scope,p_action,p_digest);
 return true;
end
$$;
create function gate_lab.apply(p_body text) returns uuid
 language plpgsql security definer set search_path=pg_catalog,gate_lab,pg_temp as $$
declare
 b jsonb := p_body::jsonb;
 req text := b->>'request_id';
 request_digest text := encode(sha256(convert_to(p_body,'UTF8')),'hex');
 chosen gate_lab.approval%rowtype;
 receipt_id uuid;
begin
 select * into chosen from gate_lab.approval a where a.id=req for update;
 if not found or chosen.writer<>session_user or chosen.reviewer=session_user
    or row(chosen.scope,chosen.action,chosen.digest)
       is distinct from row(b->>'scope',b->>'action',request_digest)
    or exists (select 1 from gate_lab.receipt r where r.id=req)
 then return null; end if;
 receipt_id := gen_random_uuid();
 insert into gate_lab.effect values(req,session_user,p_body);
 insert into gate_lab.receipt values(req,receipt_id,session_user,chosen.reviewer,request_digest);
 insert into gate_lab.outbox(id,delivery_key,receipt,digest,state)
   values(req,chosen.scope||':'||req,receipt_id,request_digest,'pending');
 return receipt_id;
end
$$;
revoke all on all functions in schema gate_lab from public;
revoke all on all tables in schema gate_lab from public,gate_writer,gate_reviewer;
grant execute on function gate_lab.approve(text,text,text,text),gate_lab.apply(text) to gate_writer,gate_reviewer;
"""


def test(db, continue_after_enqueue=None):
    def sql(statement, actor=None, **params):
        argv = ["docker", "exec", "-i"]
        if actor is not None:
            argv += ["-e", f"PGPASSWORD=ephemeral_{actor}_only"]
        argv += [db, "psql", "-XqAt", "-w", "-d", "postgres", "-v", "ON_ERROR_STOP=1"]
        argv += ["-U", "postgres"] if actor is None else ["-h", "127.0.0.1", "-U", "gate_" + actor]
        for key, val in params.items():
            argv += ["-v", f"{key}={val}"]
        result = subprocess.run(argv, input=statement, text=True, capture_output=True, timeout=12)
        if result.returncode:
            raise RuntimeError("isolated SQL step failed: " + result.stderr)
        return result.stdout.strip()

    for _ in range(35):
        ready = subprocess.run(["docker", "exec", db, "pg_isready", "-h", "127.0.0.1",
                                "-U", "postgres"], capture_output=True, timeout=5)
        if ready.returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("isolated PostgreSQL never became ready")
    print(sql("select version();"), flush=True)
    sql(SCHEMA)
    assert sql("select session_user;", "writer") == "gate_writer"
    assert sql("select session_user;", "reviewer") == "gate_reviewer"
    source = b'{"request_id":"INTEGRATED-1","scope":"scope-a","action":"record","body":{"label":"Caf\\u00e9","amount":17}}'
    equivalent = b'{"action":"record","body":{"amount":17,"label":"Cafe\\u0301"},"scope":"scope-a","request_id":"INTEGRATED-1"}'
    canonical = prior.canonical(source)
    assert prior.canonical(equivalent) == canonical
    digest = hashlib.sha256(canonical).hexdigest()

    assert sql("select gate_lab.approve('INTEGRATED-1','scope-a','record',:'digest');",
               "writer", digest=digest) == "f"
    assert sql("select gate_lab.approve('INTEGRATED-1','scope-a','record',:'digest');",
               "reviewer", digest=digest) == "t"
    assert sql("select writer||':'||reviewer||':'||digest from gate_lab.approval;") == (
        "gate_writer:gate_reviewer:" + digest)

    def apply(raw, actor):
        text = prior.canonical(raw).decode("utf-8")
        return sql("select coalesce(gate_lab.apply(:'canonical')::text,'denied');", actor, canonical=text)

    count = ("select (select count(*) from gate_lab.effect)||':'||"
             "(select count(*) from gate_lab.receipt)||':'||(select count(*) from gate_lab.outbox);")
    assert apply(source, "reviewer") == "denied" and sql(count) == "0:0:0"
    assert apply(source.replace(b'"amount":17', b'"amount":18'), "writer") == "denied"
    assert sql(count) == "0:0:0"
    print("PASS INTEGRATED-GATE-1 authenticated reviewer cannot write; matching writer with altered canonical digest also leaves 0:0:0", flush=True)

    receipt = apply(equivalent, "writer")
    assert receipt != "denied" and sql(count) == "1:1:1"
    actual = sql(
        "select e.writer||':'||r.reviewer||':'||o.delivery_key||':'||r.digest||':'||r.receipt::text"
        " from gate_lab.effect e join gate_lab.receipt r using (id) join gate_lab.outbox o using (id)"
        " where e.id='INTEGRATED-1' and e.writer=r.writer and o.receipt=r.receipt"
        " and o.digest=r.digest and o.state='pending' and e.canonical=:'body';",
        body=canonical.decode("utf-8"))
    assert actual == f"gate_writer:gate_reviewer:scope-a:INTEGRATED-1:{digest}:{receipt}"
    print("PASS INTEGRATED-GATE-1 approved canonical request produced one joined state/receipt/pending intent with exact actor, reviewer, key and digest", flush=True)
    if continue_after_enqueue is not None:
        continue_after_enqueue(db, sql)


if __name__ == "__main__":
    container = subprocess.check_output([
        "docker", "run", "--detach", "--network", "none",
        "-e", "POSTGRES_PASSWORD=ephemeral_admin_only",
        "-e", "POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256",
        "postgres:16.16"
    ], text=True, timeout=90).strip()
    try:
        test(container)
    except Exception:
        subprocess.run(["docker", "logs", container], timeout=15, check=False)
        raise
    finally:
        subprocess.run(["docker", "rm", "-fv", container], timeout=15, check=False,
                       stdout=subprocess.DEVNULL)
