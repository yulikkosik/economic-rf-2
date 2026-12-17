"""Local supervisor test: real SIGKILL, simulated worker, no external services."""
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from core import (Coordinator, DispatchNeedsReconciliation, LocalFileBackend,
                  ReservationConflict, ReviewRejected, validate_state)

fixture = Path("docs/chat-history/reservations-v7.json")
plan, ref = "DOT-CORE-EXIT-SMOKE-01", "artifact://local/exit-smoke"
proof = "proof://local-supervisor/reaped-child"
digest = lambda value: hashlib.sha256(value).hexdigest()

def dispatch(root):
    backend = LocalFileBackend.from_fixture(fixture, root / "state.json")
    c = Coordinator(backend, clock=lambda: 1000)
    c.reserve("gemini", plan, "coordinator-pilot/exit-smoke",
              ["Перевірити відновлення диспетчера"], source="manual", started_at="2026-12-17")

    def effect(intent):
        with (root / "result.json").open("x") as f:
            json.dump(dict(plan=plan, intent=intent, run_ref=ref, value=123456779+987654321), f)
            f.flush()
            os.fsync(f.fileno())
        print("result-ready", flush=True)
        while True:
            signal.pause()
    c.dispatch_once(plan, effect)
    raise AssertionError("dispatch unexpectedly returned")


def supervise(root):
    child = subprocess.Popen([sys.executable, __file__, "dispatch", str(root)],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "result-ready"
        data = (root / "result.json").read_bytes()
        row = json.loads(data)
        claim = dict(plan_id=plan, intent_id=row["intent"], run_ref=ref, proof_ref=proof)
        assert row["plan"] == plan and row["run_ref"] == ref and row["value"] == 1111111100
        backend = LocalFileBackend(root / "state.json")
        evidence = b"local review: artifact hash and known arithmetic matched"

        def verify_exit(request):
            # Authority is this supervisor's handle for the exact child (not PID
            # lookup) and the receipt produced in the private per-attempt directory.
            return (request == claim and child.returncode == -signal.SIGKILL
                    and (root / "result.json").read_bytes() == data)

        def verify_review(request):
            return (request["reviewer_identity"] == "local-reviewer"
                    and request["intent_id"] == row["intent"]
                    and request["artifact_bytes"] == data
                    and request["review_evidence_bytes"] == evidence)

        c = Coordinator(backend, clock=lambda: 1001, dispatch_exit_verifier=verify_exit,
                        review_verifier=verify_review)
        assert c.reconcile(row["intent"], "found", run_ref=ref) == "in_flight"
        try:
            c.recover_confirmed_dispatch(**claim)
        except ReviewRejected:
            print("Live dispatcher: positive receipt alone cannot authorize recovery")
        else:
            raise AssertionError("live dispatch was promoted")
        try:
            c.acquire_lease(plan, "sim-worker", 5)
        except ReservationConflict:
            print("Live dispatcher: new lease denied")
        else:
            raise AssertionError("live dispatch received a lease")

        child.kill()
        assert child.wait(timeout=5) == -signal.SIGKILL
        print("Supervisor reaped originating child after SIGKILL before dispatch receipt")
        c = Coordinator(LocalFileBackend(root / "state.json"), clock=lambda: 1002,
                        dispatch_exit_verifier=verify_exit, review_verifier=verify_review)
        try:
            c.dispatch_once(plan, lambda _: sys.exit("duplicate dispatch"))
        except DispatchNeedsReconciliation:
            print("Fresh coordinator: duplicate worker launch denied")
        else:
            raise AssertionError("duplicate worker launch was allowed")
        assert c.recover_confirmed_dispatch(**claim) == "dispatched"
        assert c.recover_confirmed_dispatch(**claim) == "dispatched"
        fence = c.acquire_lease(plan, "sim-worker", 5)
        assert c.accept_result(
            plan, "sim-worker", fence, ref, author="sim-author", reviewer="local-reviewer",
            author_identity="sim-author", reviewer_identity="local-reviewer",
            intent_id=row["intent"], content_sha256=digest(data), review_evidence_ref="review://local",
            review_evidence_sha256=digest(evidence), artifact_bytes=data, review_evidence_bytes=evidence,
        ) == "accepted"
        c = Coordinator(backend, clock=lambda: 1008)
        assert c.finish(plan) == "finished"
        assert c.finish(plan) == "duplicate"
        final = backend.load().value
        validate_state(final)
        assert final["reservations_v7"]["plans"]["gemini"] is None
        assert sum(x["id"] == plan for x in final["reservations_v7"]["history"]) == 1
        assert len(list(root.glob("result*.json"))) == 1
        print("Recovered 1111111100, accepted and archived once, released the slot")
        print("LOCAL SIGKILL SMOKE PASS")
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)
        child.stdout.close()

if len(sys.argv) > 1 and sys.argv[1] == "dispatch":
    dispatch(Path(sys.argv[2]))
else:
    with tempfile.TemporaryDirectory() as tmp:
        supervise(Path(tmp))
