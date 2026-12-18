"""Sandbox only: deliver the genuine gated pending intent to the prior test receiver."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("integrated_gate", HERE / "integrated_gate_rehearsal.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def session(db, name):
    def sql(statement, **params):
        command = ["docker", "exec", "-i", db, "psql", "-XqAt", "-U", "postgres",
                   "-d", name, "-v", "ON_ERROR_STOP=1"]
        for key, value in params.items():
            command += ["-v", f"{key}={value}"]
        return subprocess.run(command, input=statement, text=True, capture_output=True,
                              timeout=12, check=True).stdout.strip()
    return sql


def prepare_receiver(db, sender):
    sender("create database synthetic_receiver;")
    receiver = session(db, "synthetic_receiver")

    # Reuse exactly the previously tested receiver SQL, not the loss-ACK driver.
    fixture = (HERE / "synthetic_receiver_rehearsal.sh").read_text(encoding="utf-8")
    header = "receiver <<'SQL'\n"
    if fixture.count(header) != 1:
        raise ValueError("ambiguous synthetic receiver SQL block")
    receiver(fixture.split(header)[1].split("\nSQL\n", 1)[0])
    return receiver


def delivery_api(sender, receiver):
    row = json.loads(sender(
        "select row_to_json(q) from (select o.id,o.delivery_key,o.digest,o.receipt as local_receipt,e.canonical"
        " from gate_lab.outbox o join gate_lab.effect e using(id)"
        " where o.state='pending' and o.receiver_receipt is null) q;"))
    assert row["id"] == "INTEGRATED-1" and row["delivery_key"] == "scope-a:INTEGRATED-1"
    assert hashlib.sha256(row["canonical"].encode("utf-8")).hexdigest() == row["digest"]

    def deliver(payload, before_mark=None, after_mark=None):
        response = receiver("select coalesce(accept_delivery(:'key',:'body',:'digest')::text,'denied');",
                            key=row["delivery_key"], body=payload, digest=row["digest"])
        if response == "denied":
            return False
        assert re.fullmatch(r"[0-9a-f-]{36}", response)
        verified = receiver(
            "select r.receipt from receiver_receipt r join receiver_effect e using(delivery_key)"
            " where r.delivery_key=:'key' and r.digest=:'digest' and e.payload=:'body';",
            key=row["delivery_key"], digest=row["digest"], body=row["canonical"])
        assert verified == response
        if before_mark is not None:
            before_mark(response)
        marked = sender(
            "update gate_lab.outbox o set state='delivered',receiver_receipt=:'ack'::uuid"
            " where o.id=:'id' and o.delivery_key=:'key' and o.digest=:'digest'"
            " and o.state='pending' and o.receiver_receipt is null and o.receipt=:'local_receipt'::uuid"
            " and exists(select 1 from gate_lab.effect e where e.id=o.id and"
            " encode(sha256(convert_to(e.canonical,'UTF8')),'hex')=o.digest)"
            " returning receiver_receipt;",
            id=row["id"], key=row["delivery_key"], digest=row["digest"], ack=response,
            local_receipt=row["local_receipt"])
        if marked == response:
            outcome = "marked"
        elif not marked:
            reread = sender(
                "select o.receiver_receipt from gate_lab.outbox o join gate_lab.effect e using(id)"
                " join gate_lab.receipt r using(id)"
                " where o.id=:'id' and o.delivery_key=:'key' and o.digest=:'digest'"
                " and o.receipt=:'local_receipt'::uuid and r.receipt=o.receipt and r.digest=o.digest"
                " and o.state='delivered' and encode(sha256(convert_to(e.canonical,'UTF8')),'hex')=o.digest;",
                id=row["id"], key=row["delivery_key"], digest=row["digest"],
                local_receipt=row["local_receipt"])
            if reread != response:
                raise AssertionError("sender mark missing without an exact already-delivered match")
            outcome = "already_marked_same_receipt"
        else:
            raise AssertionError("unexpected sender-mark receipt")
        if after_mark is not None:
            after_mark(outcome)
        return response

    return row, deliver


def run_delivery(db, sender):
    receiver = prepare_receiver(db, sender)
    row, deliver = delivery_api(sender, receiver)
    altered = row["canonical"].replace('"amount":17', '"amount":18', 1)
    assert altered != row["canonical"]
    assert not deliver(altered)
    assert receiver("select (select count(*) from receiver_effect)||':'||(select count(*) from receiver_receipt);") == "0:0"
    assert sender("select state||':'||(receiver_receipt is null) from gate_lab.outbox;") == "pending:true"
    print("PASS INTEGRATED-DELIVERY-02 altered persisted-intent payload with original digest denied; zero receiver rows and sender still pending", flush=True)

    assert deliver(row["canonical"])
    assert receiver("select (select count(*) from receiver_effect)||':'||(select count(*) from receiver_receipt);") == "1:1"
    receipt = receiver("select receipt::text from receiver_receipt where delivery_key=:'key' and digest=:'digest';",
                       key=row["delivery_key"], digest=row["digest"])
    assert sender(
        "select o.state||':'||o.receiver_receipt::text from gate_lab.outbox o"
        " join gate_lab.receipt r using(id) join gate_lab.effect e using(id)"
        " where o.id=:'id' and o.delivery_key=:'key' and o.digest=r.digest and o.receipt=r.receipt;",
        id=row["id"], key=row["delivery_key"]) == "delivered:" + receipt
    assert sender("select (select count(*) from gate_lab.effect)||':'||(select count(*) from gate_lab.receipt)||':'||(select count(*) from gate_lab.outbox where state='delivered');") == "1:1:1"
    print("PASS INTEGRATED-DELIVERY-02 actual authenticated gated intent delivered once to separate synthetic receiver DB; exact persisted matching receipt and counts 1:1", flush=True)


if __name__ == "__main__":
    db = subprocess.check_output([
        "docker", "run", "--detach", "--network", "none",
        "-e", "POSTGRES_PASSWORD=ephemeral_admin_only",
        "-e", "POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256", "postgres:16.16"
    ], text=True, timeout=90).strip()
    try:
        gate.test(db, continue_after_enqueue=run_delivery)
    except Exception:
        subprocess.run(["docker", "logs", db], timeout=15, check=False)
        raise
    finally:
        subprocess.run(["docker", "rm", "-fv", db], timeout=15, check=False, stdout=subprocess.DEVNULL)
