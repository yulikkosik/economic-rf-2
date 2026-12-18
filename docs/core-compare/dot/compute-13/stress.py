"""Bounded, offline deployment tests for the pinned coordinator runtime."""
import argparse
import copy
import hashlib
import json
import multiprocessing as mp
import os
import resource
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from core import (Coordinator, DispatchNeedsReconciliation, LocalFileBackend,
                  ReservationConflict, ReviewRejected, migrate_v7_for_dot_pilot,
                  validate_v7)

CTX = mp.get_context("fork")
FIXTURE_BLOB = "093ca0271eb434a58340dc039ada75e3640cafb9"
PLAN = "DOT-CORE-COMPUTE-13-FIXTURE"


def enforce(ok, name):
    if not ok:
        raise RuntimeError(name)


def write_receipt(path, payload):
    with path.open("x", encoding="utf-8") as f:
        json.dump(payload, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    dirfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)


def reserve(backend, plan=PLAN):
    Coordinator(backend).reserve("dot", plan, "sandbox/wave13",
                                 ["Fixed local integrity test"], source="manual",
                                 started_at="2026-12-18")


def store_at(folder, doc):
    f = folder / "input.json"
    f.write_text(json.dumps(doc))
    return LocalFileBackend.from_fixture(f, folder / "state.json")


def compatibility(folder, legacy, expanded, old):
    validate_v7(legacy)
    validate_v7(expanded)
    a = store_at(folder, legacy)
    try:
        reserve(a)
    except ReservationConflict:
        pass
    else:
        raise RuntimeError("legacy reservation granted a nonexisting slot")
    for n, doc in (("legacy", legacy), ("expanded", expanded)):
        f = folder / (n + ".json")
        f.write_text(json.dumps(doc))
        r = subprocess.run(
            [sys.executable, "-I", "-c",
             "import sys,json;sys.path.insert(0,sys.argv[1]);from core import validate_v7;validate_v7(json.load(open(sys.argv[2])))",
             str(old), str(f)], capture_output=True, text=True, timeout=10)
        expected = r.returncode == 0 if n == "legacy" else (
            r.returncode != 0 and "InvalidState" in r.stderr)
        enforce(expected, "legacy reader compatibility control: " + n)
    enforce(all(expanded["plans"][k] == v for k, v in legacy["plans"].items()),
            "pre-existing slots not preserved")
    enforce(expanded["history"] == legacy["history"], "pre-existing history not preserved")
    return {"new_reader_both_schemas": True, "old_reader_rejects_expanded": True}


def contender(state, gate, ready, slot):
    ready.put(slot)
    if not gate.wait(8):
        raise RuntimeError("waiting for reservation barrier")
    try:
        reserve(LocalFileBackend(state), PLAN + "-" + str(slot))
    except ReservationConflict:
        sys.exit(2)


def contention(folder, doc):
    b = store_at(folder, doc)
    n = 6
    gate, ready = CTX.Event(), CTX.Queue()
    workers = [CTX.Process(target=contender, args=(folder/"state.json", gate, ready, i))
               for i in range(n)]
    for p in workers:
        p.start()
    try:
        for _ in workers:
            ready.get(timeout=8)
        enforce(all(p.is_alive() for p in workers), "reservation barrier did not overlap six processes")
        gate.set()
        for p in workers:
            p.join(10)
        enforce(sorted(p.exitcode for p in workers) == [0] + [2] * (n-1),
                "exactly one reservation and five conflicts required")
        current = b.load().value
        enforce(len(current["reservation_origins"]) == 1, "duplicated reservation origin")
        enforce(current["reservations_v7"]["plans"]["android"] == doc["plans"]["android"],
                "another owner changed")
        return {"at_barrier": n, "accepted": 1, "conflicts": 5}
    finally:
        for p in workers:
            if p.is_alive():
                p.kill()
            p.join()


def crash_worker(state, receipt):
    c = Coordinator(LocalFileBackend(state))
    def effect(intent):
        write_receipt(receipt, {"plan_id": PLAN, "intent_id": intent, "run_ref": "local://fixture/42"})
        os.kill(os.getpid(), signal.SIGKILL)
    c.dispatch_once(PLAN, effect)


def crash(folder, doc):
    b = store_at(folder, doc)
    path = folder / "receipt.json"
    reserve(b)
    p = CTX.Process(target=crash_worker, args=(folder/"state.json", path))
    p.start()
    p.join(10)
    if p.is_alive():
        p.kill()
        p.join()
        raise RuntimeError("fixture process did not terminate naturally")
    enforce(p.exitcode == -signal.SIGKILL, "actual SIGKILL not observed")
    receipt = json.loads(path.read_text())
    before = path.read_bytes()
    intent, run_ref = receipt["intent_id"], receipt["run_ref"]
    def verified(claim):
        return (p.exitcode == -signal.SIGKILL and claim == {**receipt, "proof_ref":"local://waitpid"}
                and path.read_bytes() == before)
    c = Coordinator(LocalFileBackend(folder/"state.json"), dispatch_exit_verifier=verified)
    try:
        c.dispatch_once(PLAN, lambda _: (_ for _ in ()).throw(RuntimeError("second effect")))
    except DispatchNeedsReconciliation:
        pass
    else:
        raise RuntimeError("crash restored dispatch automatically")
    enforce(c.reconcile(intent, "found", run_ref=run_ref) == "in_flight", "premature finalization")
    try:
        c.recover_confirmed_dispatch(PLAN, intent, run_ref=run_ref, proof_ref="local://wrong")
    except ReviewRejected:
        pass
    else:
        raise RuntimeError("false termination proof accepted")
    enforce(c.recover_confirmed_dispatch(PLAN, intent, run_ref=run_ref, proof_ref="local://waitpid")
            == "dispatched", "valid proof failed")
    enforce(path.read_bytes() == before, "receipt rewritten")
    enforce(b.load().value["dispatch_intents"][intent]["run_ref"] == run_ref, "receipt not persisted")
    return {"signal": "SIGKILL", "second_effect": False, "terminal_proof_required": True}


def rollback(folder, legacy, expanded):
    b = store_at(folder, legacy)
    initial = b.load()
    promoted = copy.deepcopy(initial.value)
    promoted["reservations_v7"] = expanded
    enforce(b.compare_and_swap(initial.revision, promoted), "staged schema cutover failed")
    empty_expanded = b.load()
    enforce(b.compare_and_swap(empty_expanded.revision, initial.value), "quiescent rehearsal failed")
    enforce(b.load().value == initial.value, "pre-cutover state not restored")
    enforce(b.compare_and_swap(b.load().revision, promoted), "second rehearsal migration failed")
    cutover = b.load()
    reserve(b)
    winner = b.load()
    enforce(cutover.revision != winner.revision, "concurrent reservation did not change revision")
    enforce(not b.compare_and_swap(cutover.revision, initial.value), "stale rollback erased changes")
    enforce(b.load() == winner, "concurrent reservation lost")
    return {"quiescent_rehearsal_restored": True, "stale_rollback_denied": True}


def lane(name, folder, legacy, expanded, old, gate, ready, q):
    try:
        ready.put(name)
        enforce(gate.wait(10), "lane barrier timeout")
        begin = time.monotonic()
        result = {
            "compatibility": lambda: compatibility(folder, legacy, expanded, old),
            "contention": lambda: contention(folder, expanded),
            "crash": lambda: crash(folder, expanded),
            "rollback": lambda: rollback(folder, legacy, expanded),
        }[name]()
        q.put((name, {"result":result, "seconds":round(time.monotonic()-begin, 4),
                      "max_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      "max_child_rss_kib":resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss}))
    except Exception as e:
        q.put((name, {"error":repr(e)}))
        sys.exit(1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("fixture", type=Path)
    p.add_argument("old_runtime", type=lambda v: Path(v).resolve())
    n = p.parse_args()
    raw = n.fixture.read_bytes()
    sha = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    enforce(sha == FIXTURE_BLOB, "unexpected fixture")
    doc = json.loads(raw)
    expanded = migrate_v7_for_dot_pilot(doc)
    gate, ready, output = CTX.Event(), CTX.Queue(), CTX.Queue()
    with tempfile.TemporaryDirectory(prefix="dot-wave13-") as work:
        names = ["compatibility", "contention", "crash", "rollback"]
        lanes = []
        for name in names:
            folder = Path(work) / name
            folder.mkdir()
            runner = CTX.Process(target=lane, args=(name, folder, doc, expanded,
                                                     n.old_runtime, gate, ready, output))
            runner.start()
            lanes.append(runner)
        try:
            for _ in lanes:
                ready.get(timeout=10)
            enforce(all(p.is_alive() for p in lanes), "four lanes not simultaneously ready")
            begin = time.monotonic()
            gate.set()
            result = dict(output.get(timeout=20) for _ in lanes)
            for runner in lanes:
                runner.join(10)
            enforce(all(p.exitcode == 0 for p in lanes), repr(result))
            enforce(n.fixture.read_bytes()==raw, "input fixture changed")
            print(json.dumps({"passed": len(result), "lanes_at_barrier": len(lanes), "lanes": result,
                              "wall_seconds": round(time.monotonic()-begin, 4)}, sort_keys=True))
        finally:
            for p in lanes:
                if p.is_alive():
                    p.kill()
                p.join()


if __name__ == "__main__":
    main()
