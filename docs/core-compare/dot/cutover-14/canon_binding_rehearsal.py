"""CANON-BIND-1, disposable PostgreSQL and a deliberately narrow JSON contract.

Strict UTF-8 with unique keys and exact schema. The text label alone is normalized
to Unicode NFC (case preserved; controls and surrogates forbidden). The amount is
a JSON integer 0..1e9, not bool, float, exponent, or string. Keys are sorted and
separators compact in the resulting UTF-8. This is not a general JSON standard.
"""
import hashlib
import json
import re
import subprocess
import time
import unicodedata


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def bad_constant(value):
    raise ValueError("non-finite number")


def canonical(raw):
    if len(raw) > 2048:
        raise ValueError("request too large")
    data = json.loads(raw.decode("utf-8", errors="strict"),
                      object_pairs_hook=unique, parse_constant=bad_constant)
    if (not isinstance(data, dict) or set(data) != {"request_id", "scope", "action", "body"}
            or not isinstance(data["request_id"], str)
            or not re.fullmatch(r"[A-Z0-9-]{1,40}", data["request_id"])
            or data["scope"] not in ("scope-a", "scope-b")
            or data["action"] not in ("record", "adjust")):
        raise ValueError("bad request")
    body = data["body"]
    if (not isinstance(body, dict) or set(body) != {"label", "amount"}
            or type(body["amount"]) is not int or not 0 <= body["amount"] <= 10**9
            or not isinstance(body["label"], str)):
        raise ValueError("bad body")
    label = unicodedata.normalize("NFC", body["label"])
    if not 1 <= len(label) <= 64 or any(unicodedata.category(c) in {"Cc", "Cs"} for c in label):
        raise ValueError("bad label")
    body["label"] = label
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


SCHEMA = """
create role canon_reviewer;
create role canon_writer;
create schema canon_lab authorization postgres;
revoke all on schema canon_lab from public;
grant usage on schema canon_lab to canon_reviewer,canon_writer;
create table canon_lab.approval (
 request_id text primary key, scope text not null, op text not null, digest text not null
);
create table canon_lab.effect (request_id text primary key, payload text not null);
create table canon_lab.receipt (
 request_id text primary key, digest text not null, receipt uuid not null
);
create function canon_lab.approve(p_id text,p_scope text,p_op text,p_digest text) returns void
 language sql security definer set search_path=pg_catalog,canon_lab,pg_temp as $$
 insert into canon_lab.approval values(p_id,p_scope,p_op,p_digest);
$$;
create function canon_lab.apply(p_canonical text) returns uuid
 language plpgsql security definer set search_path=pg_catalog,canon_lab,pg_temp as $$
declare
 b jsonb := p_canonical::jsonb;
 id text := b->>'request_id';
 reviewed canon_lab.approval%rowtype;
 digest_now text := encode(sha256(convert_to(p_canonical,'UTF8')), 'hex');
 prior_receipt uuid;
begin
 select * into reviewed from canon_lab.approval a where a.request_id=id for update;
 if not found or row(reviewed.scope,reviewed.op,reviewed.digest)
    is distinct from row(b->>'scope',b->>'action',digest_now) then return null; end if;
 select receipt into prior_receipt from canon_lab.receipt r where r.request_id=id and r.digest=digest_now;
 if found then return prior_receipt; end if;
 insert into canon_lab.effect values(id,p_canonical);
 prior_receipt:=gen_random_uuid();
 insert into canon_lab.receipt values(id,digest_now,prior_receipt);
 return prior_receipt;
end
$$;
revoke all on all functions in schema canon_lab from public;
grant execute on function canon_lab.approve(text,text,text,text) to canon_reviewer;
grant execute on function canon_lab.apply(text) to canon_writer;
"""


def test(db):
    def sql(statement, **params):
        program = ["docker", "exec", "-i", db, "psql", "-XqAt", "-U", "postgres",
                   "-v", "ON_ERROR_STOP=1"]
        for key, value in params.items():
            program.extend(["-v", f"{key}={value}"])
        return subprocess.run(program, input=statement, text=True, capture_output=True,
                              timeout=12, check=True).stdout.strip()

    for _ in range(35):
        ready = subprocess.run(["docker", "exec", db, "pg_isready", "-h", "127.0.0.1",
                                "-U", "postgres"], capture_output=True, timeout=5)
        if ready.returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("isolated PostgreSQL never became ready")
    print(sql("select version();"), flush=True)
    first = b'{"request_id":"CANON-1","body":{"label":"Caf\\u00e9","amount":17},"scope":"scope-a","action":"record"}'
    reordered = b'{"action":"record","scope":"scope-a","body":{"amount":17,"label":"Cafe\\u0301"},"request_id":"CANON-1"}'
    good = canonical(first)
    assert good == canonical(reordered)
    malformed = [
        first.replace(b'"amount":17', b'"amount":17.0'), first.replace(b'"amount":17', b'"amount":true'),
        first.replace(b'"amount":17', b'"amount":17,"amount":17'),
        first.replace(b'"amount":17', b'"amount":1e1'),
        first.replace(b'"Caf\\u00e9"', b'"a\\ud800"'),
        first[:-1] + b',"digest":"injected"}',
    ]
    for raw in malformed:
        try:
            canonical(raw)
        except (ValueError, UnicodeError):
            pass
        else:
            raise AssertionError("malformed value produced approved bytes")
    digest = hashlib.sha256(good).hexdigest()
    print("PASS CANON-BIND-1 sorted keys and UTF-8 NFC equivalent; duplicate keys, floats/exponents/bools, malformed Unicode and caller digest denied", flush=True)

    sql(SCHEMA)
    sql("set role canon_reviewer; select canon_lab.approve('CANON-1','scope-a','record', :'review_digest');",
        review_digest=digest)
    assert sql("select scope||':'||op||':'||digest from canon_lab.approval;") == "scope-a:record:" + digest

    def dispatch(raw):
        return sql("set role canon_writer; select coalesce(canon_lab.apply(:'canonical')::text,'denied');",
                   canonical=canonical(raw).decode("utf-8"))

    for raw in (first.replace(b'"amount":17', b'"amount":18'),
                first.replace(b'"scope-a"', b'"scope-b"'),
                first.replace(b'"record"', b'"adjust"')):
        assert dispatch(raw) == "denied"
        assert sql("select (select count(*) from canon_lab.effect)||':'||(select count(*) from canon_lab.receipt);") == "0:0"
    print("PASS CANON-BIND-1 separately approved digest/scope/action denied a changed body, scope or action at same request ID with zero effects and receipts", flush=True)
    original = dispatch(first)
    assert re.fullmatch(r"[0-9a-f-]{36}", original)
    assert dispatch(reordered) == original and dispatch(first) == original
    assert sql("select (select count(*) from canon_lab.effect)||':'||(select count(*) from canon_lab.receipt);") == "1:1"
    assert sql("select encode(sha256(convert_to(e.payload,'UTF8')),'hex')||':'||r.digest||':'||r.receipt::text"
               " from canon_lab.effect e join canon_lab.receipt r using(request_id) where request_id='CANON-1';") == (
                   digest + ":" + digest + ":" + original)
    print("PASS CANON-BIND-1 same canonical request and reordering returned the original receipt with count 1:1", flush=True)


if __name__ == "__main__":
    container = subprocess.check_output([
        "docker", "run", "--detach", "--network", "none", "-e", "POSTGRES_PASSWORD=ephemeral_test_only",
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
