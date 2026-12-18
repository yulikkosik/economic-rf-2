"""Single-node crash/recovery of the real integrated sender and synthetic receiver."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
PRIOR = HERE / "integrated_restart_rehearsal.py"
spec = importlib.util.spec_from_file_location("integrated_worker", PRIOR)
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)
delivery = prior.delivery


def docker(*args):
    result = subprocess.run(["docker", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT if args[0] == "logs" else None,
                            text=True, check=True, timeout=90 if args[0] == "run" else 25)
    return result.stdout.strip()


def after_enqueue(db, sender):
    receiver = delivery.prepare_receiver(db, sender)
    sender("""
    create table gate_lab.db_restart_audit (prior text, resulting text, receipt uuid);
    create function gate_lab.log_db_restart_transition() returns trigger language plpgsql as $$
    begin
      insert into gate_lab.db_restart_audit values(old.state,new.state,new.receiver_receipt);
      return new;
    end
    $$;
    create trigger track_db_restart_update after update of state on gate_lab.outbox
     for each row execute function gate_lab.log_db_restart_transition();
    """)
    disk_id = docker("inspect", "--format", "{{.Id}}|{{json .Mounts}}", db)
    mount_text = disk_id.split("|", 1)[1]
    assert any(m["Destination"] == "/var/lib/postgresql/data" for m in json.loads(mount_text))
    identity = sender("select system_identifier from pg_control_system();")
    assert identity.isdecimal()
    assert sender("select current_setting('fsync')||':'||current_setting('synchronous_commit');") == "on:on"
    row, deliver = delivery.delivery_api(sender, receiver)
    observed = []

    class HoldAcknowledgment(Exception):
        pass

    def before_mark(receipt):
        observed.append(receipt)
        raise HoldAcknowledgment

    try:
        deliver(row["canonical"], before_mark=before_mark)
    except HoldAcknowledgment:
        pass
    assert len(observed) == 1
    receipt = observed[0]

    sender_pending = "select state||':'||(receiver_receipt is null) from gate_lab.outbox;"
    audit_count = "select count(*) from gate_lab.db_restart_audit;"
    receiver_count = "select (select count(*) from receiver_effect)||':'||(select count(*) from receiver_receipt);"
    exact = ("select r.receipt from receiver_receipt r join receiver_effect e using(delivery_key)"
             " where r.delivery_key=:'key' and r.digest=:'digest' and e.payload=:'body';")
    bound = dict(key=row["delivery_key"], digest=row["digest"], body=row["canonical"])
    assert sender(sender_pending) == "pending:true" and sender(audit_count) == "0"
    assert receiver(receiver_count) == "1:1" and receiver(exact, **bound) == receipt

    preceding = docker("logs", db)
    docker("kill", "--signal=KILL", db)
    assert docker("inspect", "--format", "{{.State.Status}}:{{.State.ExitCode}}", db) == "exited:137"
    assert docker("start", db) == db
    for _ in range(25):
        probe = subprocess.run(["docker", "exec", db, "pg_isready", "-h", "127.0.0.1",
                                "-U", "postgres"], capture_output=True, timeout=5)
        if probe.returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("PostgreSQL recovery readiness timed out")
    assert docker("inspect", "--format", "{{.Id}}|{{json .Mounts}}", db) == disk_id
    logs = docker("logs", db)
    assert logs.startswith(preceding)
    recovery = logs[len(preceding):]
    for marker in ("database system was interrupted", "automatic recovery in progress",
                   "redo starts at", "database system is ready to accept connections"):
        assert marker in recovery, marker
        # Print only native PostgreSQL lines for this resumed startup, not the baseline.
        print(next(line for line in recovery.splitlines() if marker in line), flush=True)
    sender = delivery.session(db, "postgres")
    receiver = delivery.session(db, "synthetic_receiver")
    assert sender("select system_identifier from pg_control_system();") == identity
    assert sender(sender_pending) == "pending:true" and sender(audit_count) == "0"
    assert receiver(receiver_count) == "1:1" and receiver(exact, **bound) == receipt
    print("PASS INTEGRATED-DB-RESTART-07 PostgreSQL SIGKILL exit 137; same container, mount and system identity recovered exact original receipt while sender remained pending with zero marks", flush=True)

    with subprocess.Popen([sys.executable, "-I", "-B", str(PRIOR), "--worker", db, "resume"],
                          text=True, stdout=subprocess.PIPE) as worker:
        try:
            output, _ = worker.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.communicate(timeout=5)
            raise
        assert worker.returncode == 0
        resumed = json.loads(output)
        assert resumed == {"pid": worker.pid, "key": row["delivery_key"], "receipt": receipt}
    assert receiver(receiver_count) == "1:1" and receiver(exact, **bound) == receipt
    assert sender("select state||':'||receiver_receipt::text from gate_lab.outbox;") == "delivered:" + receipt
    assert sender("select prior||':'||resulting||':'||receipt::text from gate_lab.db_restart_audit;") == (
        "pending:delivered:" + receipt)
    assert sender("select (select count(*) from gate_lab.effect)||':'||"
                  "(select count(*) from gate_lab.receipt)||':'||"
                  "(select count(*) from gate_lab.outbox)||':'||"
                  "(select count(*) from gate_lab.db_restart_audit);") == "1:1:1:1"
    print("PASS INTEGRATED-DB-RESTART-07 fresh worker used exact pre-crash receiver receipt; final sender 1:1:1:1 and receiver 1:1", flush=True)


if __name__ == "__main__":
    db = docker("run", "--detach", "--network", "none", "-e", "POSTGRES_PASSWORD=ephemeral_admin_only",
                "-e", "POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256", "postgres:16.16",
                "-c", "fsync=on", "-c", "synchronous_commit=on")
    try:
        delivery.gate.test(db, continue_after_enqueue=after_enqueue)
    except Exception:
        print(docker("logs", db), flush=True)
        raise
    finally:
        docker("rm", "-fv", db)
