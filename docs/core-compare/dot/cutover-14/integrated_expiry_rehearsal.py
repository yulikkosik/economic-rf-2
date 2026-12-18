"""Observe lease expiry while the actual integrated canonical writer waits for its lock."""
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import time

spec = importlib.util.spec_from_file_location(
    "accepted_fence", Path(__file__).with_name("integrated_fence_rehearsal.py"))
fence = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fence)


def test(db):
    def command(actor=None, **params):
        argv = ["docker", "exec", "-i"]
        if actor is not None:
            argv += ["-e", f"PGPASSWORD=ephemeral_{actor}_only"]
        argv += [db, "psql", "-XqAt", "-w", "-d", "postgres", "-v", "ON_ERROR_STOP=1"]
        argv += ["-U", "postgres"] if actor is None else ["-h", "127.0.0.1", "-U", "gate_" + actor]
        for key, val in params.items():
            argv += ["-v", f"{key}={val}"]
        return argv

    def sql(statement, actor=None, **params):
        return subprocess.run(command(actor, **params), input=statement, capture_output=True,
                              text=True, timeout=8, check=True).stdout.strip()

    def observe(query):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if sql(query) == "1":
                return
            time.sleep(.1)
        raise RuntimeError("required isolated database lock barrier not observed")

    for _ in range(35):
        if subprocess.run(["docker", "exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                          capture_output=True, timeout=5).returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("isolated PostgreSQL did not become ready")
    print(sql("select version();"), flush=True)
    sql(fence.fenced_schema())
    canonical = fence.gate.prior.canonical(
        b'{"request_id":"EXPIRY-1","scope":"scope-a","action":"record","body":{"label":"Test","amount":17}}')
    digest = hashlib.sha256(canonical).hexdigest()
    assert sql("select gate_lab.approve('EXPIRY-1','scope-a','record',:'digest');",
               "reviewer", digest=digest) == "t"
    assert sql("select writer||':'||reviewer||':'||digest from gate_lab.approval;") == "gate_writer:gate_reviewer:" + digest
    sql("insert into gate_lab.lease values('scope-a','gate_writer',10,clock_timestamp()+interval '12 seconds');")
    processes = []
    with tempfile.TemporaryDirectory(prefix="dot-wait-") as tmp:
        def start(actor, script, name, **params):
            log = Path(tmp) / (name + ".log")
            with log.open("wb") as f:
                p = subprocess.Popen(command(actor, **params), stdin=subprocess.PIPE, stdout=f,
                                     stderr=subprocess.STDOUT)
            processes.append(p)
            p.stdin.write(script.encode())
            p.stdin.close()
            return p, log
        try:
            holder, _ = start(None, """
            set application_name='integrated-expiry-holder';
            begin;
            select fence from gate_lab.lease where scope='scope-a' for update;
            select pg_sleep_until(expires+interval '1 second') from gate_lab.lease where scope='scope-a';
            commit;
            """, "holder")
            observe("select count(*) from pg_stat_activity where application_name='integrated-expiry-holder' and wait_event='PgSleep';")
            waiter, log = start("writer", """
            set application_name='integrated-expiry-writer';
            set lock_timeout='20 seconds';
            select 'authenticated='||session_user;
            select 'result='||coalesce(gate_lab.apply(:'body',10)::text,'denied');
            """, "waiter", body=canonical.decode())
            observe("select count(*) from pg_stat_activity where application_name='integrated-expiry-writer'"
                    " and usename='gate_writer' and wait_event_type='Lock' and exists"
                    " (select 1 from gate_lab.lease l where l.scope='scope-a' and l.holder='gate_writer'"
                    " and l.fence=10 and l.expires>clock_timestamp());")
            print("PASS INTEGRATED-EXPIRY-05 actual authenticated exact-digest writer observed waiting on a lock while its current lease was valid", flush=True)
            assert waiter.wait(timeout=20) == 0 and holder.wait(timeout=10) == 0
            lines = set(log.read_text().splitlines())
            assert {"authenticated=gate_writer", "result=denied"} <= lines
        except Exception:
            for item in Path(tmp).glob("*.log"):
                print(item.read_text(), flush=True)
            raise
        finally:
            for p in processes:
                if p.poll() is None:
                    p.kill()
                    p.wait(timeout=10)
    assert sql("select holder||':'||fence||':'||(expires<=clock_timestamp()) from gate_lab.lease;") == "gate_writer:10:true"
    assert sql("select (select count(*) from gate_lab.effect)||':'||"
               "(select count(*) from gate_lab.receipt)||':'||(select count(*) from gate_lab.outbox);") == "0:0:0"
    print("PASS INTEGRATED-EXPIRY-05 lease expired before lock release; unchanged current fence denied at guarded decision, state/receipt/outbox stayed 0:0:0", flush=True)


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
