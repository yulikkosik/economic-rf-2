"""Two fresh workers race the same real authenticated adopted pending intent."""
import importlib.util
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys

script = Path(__file__).resolve()
spec = importlib.util.spec_from_file_location(
    "integrated_delivery", script.with_name("integrated_delivery_rehearsal.py"))
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)


def worker(db):
    row, deliver = delivery.delivery_api(delivery.session(db, "postgres"),
                                         delivery.session(db, "synthetic_receiver"))
    base = {"pid": os.getpid(), "key": row["delivery_key"], "digest": row["digest"]}
    print(json.dumps(dict(base, phase="pending_loaded")), flush=True)
    if input() != "send":
        raise RuntimeError("unexpected send barrier input")

    def before_mark(ack):
        print(json.dumps(dict(base, phase="receiver_verified", receipt=ack)), flush=True)
        if input() != "mark":
            raise RuntimeError("unexpected mark barrier input")

    outcomes = []
    ack = deliver(row["canonical"], before_mark=before_mark, after_mark=outcomes.append)
    assert ack and len(outcomes) == 1
    print(json.dumps(dict(base, phase="completed", receipt=ack, mark=outcomes[0])), flush=True)


def after_enqueue(db, sender):
    receiver = delivery.prepare_receiver(db, sender)
    sender("""
    create table gate_lab.delivery_audit (prior text not null, resulting text not null, receipt uuid);
    create function gate_lab.log_outbox_transition() returns trigger language plpgsql as $$
    begin
      insert into gate_lab.delivery_audit values(old.state,new.state,new.receiver_receipt);
      return new;
    end
    $$;
    create trigger track_demo_update after update of state on gate_lab.outbox
     for each row execute function gate_lab.log_outbox_transition();
    """)
    command = [sys.executable, "-I", "-B", str(script), "--worker", db]
    workers = [subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) for _ in range(2)]

    def barrier(phase):
        results = []
        for p in workers:
            with selectors.DefaultSelector() as events:
                events.register(p.stdout, selectors.EVENT_READ)
                if not events.select(timeout=15):
                    raise RuntimeError("timed out awaiting isolated " + phase)
                record = json.loads(p.stdout.readline())
            assert record["phase"] == phase and record["pid"] == p.pid
            results.append(record)
        assert len({r["pid"] for r in results}) == 2
        assert len({(r["key"], r["digest"]) for r in results}) == 1
        return results

    def release(phase):
        for p in workers:
            p.stdin.write(phase + "\n")
            p.stdin.flush()

    try:
        pending = barrier("pending_loaded")
        assert sender("select count(*) from gate_lab.outbox where state='pending';") == "1"
        release("send")
        responses = barrier("receiver_verified")
        assert responses[0]["receipt"] == responses[1]["receipt"]
        original = responses[0]["receipt"]
        assert receiver("select (select count(*) from receiver_effect)||':'||(select count(*) from receiver_receipt);") == "1:1"
        assert receiver("select receipt from receiver_receipt where delivery_key=:'key' and digest=:'digest';",
                        key=pending[0]["key"], digest=pending[0]["digest"]) == original
        assert sender("select count(*) from gate_lab.delivery_audit;") == "0"
        assert sender("select count(*) from gate_lab.outbox where state='pending';") == "1"
        print("PASS INTEGRATED-SENDER-RACE-06 two distinct workers observed the same pending intent, then both verified one receiver receipt before either sender mark", flush=True)
        release("mark")
        finished = barrier("completed")
        assert {r["mark"] for r in finished} == {"marked", "already_marked_same_receipt"}
        assert all(r["receipt"] == original for r in finished)
        assert all(p.wait(timeout=8) == 0 for p in workers)
        assert sender("select (select count(*) from gate_lab.effect)||':'||(select count(*) from gate_lab.receipt)||':'||(select count(*) from gate_lab.outbox where state='delivered')||':'||(select count(*) from gate_lab.delivery_audit);") == "1:1:1:1"
        assert sender("select prior||':'||resulting||':'||receipt::text from gate_lab.delivery_audit;") == "pending:delivered:" + original
        assert sender("select receiver_receipt from gate_lab.outbox;") == original
        assert receiver("select (select count(*) from receiver_effect)||':'||(select count(*) from receiver_receipt);") == "1:1"
        print("PASS INTEGRATED-SENDER-RACE-06 one mark and one exact read-only reconciliation; final sender 1:1:1:1 and receiver 1:1", flush=True)
    finally:
        for p in workers:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=10)
            p.stdin.close()
            p.stdout.close()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        worker(sys.argv[2])
        return
    db = subprocess.check_output([
        "docker", "run", "--detach", "--network", "none",
        "-e", "POSTGRES_PASSWORD=ephemeral_admin_only",
        "-e", "POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256", "postgres:16.16"
    ], text=True, timeout=90).strip()
    try:
        delivery.gate.test(db, continue_after_enqueue=after_enqueue)
    except Exception:
        subprocess.run(["docker", "logs", db], timeout=15, check=False)
        raise
    finally:
        subprocess.run(["docker", "rm", "-fv", db], timeout=15, check=False, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
