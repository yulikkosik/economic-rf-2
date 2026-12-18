"""Demonstrate worker-only interruption at the actual sender/receiver boundary."""
import importlib.util
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys

script = Path(__file__).resolve()
spec = importlib.util.spec_from_file_location(
    "integrated_delivery", script.with_name("integrated_delivery_rehearsal.py"))
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)


def worker(db, phase):
    sender = delivery.session(db, "postgres")
    receiver = delivery.session(db, "synthetic_receiver")
    row, deliver = delivery.delivery_api(sender, receiver)

    def after_verified_receiver(receipt):
        print(json.dumps({"pid": os.getpid(), "key": row["delivery_key"], "receipt": receipt}), flush=True)
        # Park after receiver commit/verification but before any local state transition.
        while True:
            signal.pause()

    receipt = deliver(row["canonical"], before_mark=after_verified_receiver if phase == "first" else None)
    if phase != "resume" or not receipt:
        raise AssertionError("unexpected worker result")
    print(json.dumps({"pid": os.getpid(), "key": row["delivery_key"], "receipt": receipt}), flush=True)


def after_enqueue(db, sender):
    receiver = delivery.prepare_receiver(db, sender)
    # Independent SQL observer of all actual sender state update operations.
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
    waiter = subprocess.Popen(command + ["first"], stdout=subprocess.PIPE, text=True)
    try:
        with selectors.DefaultSelector() as events:
            events.register(waiter.stdout, selectors.EVENT_READ)
            if not events.select(timeout=20):
                raise RuntimeError("receiver-commit worker barrier timed out")
            first = json.loads(waiter.stdout.readline())
        assert first["pid"] == waiter.pid and waiter.poll() is None
        assert sender("select state||':'||(receiver_receipt is null) from gate_lab.outbox;") == "pending:true"
        assert sender("select count(*) from gate_lab.delivery_audit;") == "0"
        assert receiver(
            "select r.receipt from receiver_receipt r join receiver_effect e using (delivery_key)"
            " where r.delivery_key=:'key';", key=first["key"]) == first["receipt"]
        assert receiver("select (select count(*) from receiver_effect)||':'||(select count(*) from receiver_receipt);") == "1:1"
        waiter.kill()
        assert waiter.wait(timeout=10) == -signal.SIGKILL
    finally:
        if waiter.poll() is None:
            waiter.kill()
            waiter.wait(timeout=10)
        waiter.stdout.close()
    print("PASS INTEGRATED-RESTART-03 first worker really SIGKILLed after receiver commit while sender remained pending with zero marks", flush=True)

    restarted = subprocess.Popen(command + ["resume"], stdout=subprocess.PIPE, text=True)
    try:
        stdout, _ = restarted.communicate(timeout=20)
        assert restarted.returncode == 0
    finally:
        if restarted.poll() is None:
            restarted.kill()
            restarted.wait(timeout=10)
    second = json.loads(stdout)
    assert second["pid"] == restarted.pid and second["pid"] != first["pid"]
    assert (second["key"], second["receipt"]) == (first["key"], first["receipt"])
    assert receiver("select (select count(*) from receiver_effect)||':'||(select count(*) from receiver_receipt);") == "1:1"
    assert receiver("select receipt from receiver_receipt where delivery_key=:'key';",
                    key=first["key"]) == first["receipt"]
    assert sender("select state||':'||receiver_receipt::text from gate_lab.outbox;") == "delivered:" + first["receipt"]
    assert sender("select count(*) from gate_lab.delivery_audit;") == "1"
    assert sender("select prior||':'||resulting||':'||receipt::text from gate_lab.delivery_audit;") == (
        "pending:delivered:" + first["receipt"])
    assert sender("select (select count(*) from gate_lab.effect)||':'||(select count(*) from gate_lab.receipt);") == "1:1"
    print("PASS INTEGRATED-RESTART-03 a fresh worker reused original receiver receipt and committed exactly one sender mark; one receiver effect/receipt", flush=True)


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        worker(sys.argv[2], sys.argv[3])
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
