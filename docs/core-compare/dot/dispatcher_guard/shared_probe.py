"""Isolated integration: actual dispatcher effects guarded by the pinned V7 core."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from archive_probe import ArchivedAdapter, CODE, PERIOD, dispatch, file_hash

FIXTURE_BLOB = "093ca0271eb434a58340dc039ada75e3640cafb9"
ARCHIVE_BLOB = "9634cec924d8ed6d19d38c1d4dc76a0ec45f8bca"
TABLE_BLOB = "82c2148ccdb1528a6587ee73a0831d33444026b5"
CORE_SHA = "680624d3c95104e941d8e5e2f34aa3cb0d9b1c63e9676d77926f03958d6472ac"


def checked_blob(path, expected):
    raw = path.read_bytes()
    keyed = ("blob %s\0" % len(raw)).encode() + raw
    if hashlib.sha1(keyed).hexdigest() != expected:
        raise ValueError("unexpected pinned fixture")
    return raw


def verify_inputs(a):
    if file_hash(a.runtime / "core.py") != CORE_SHA:
        raise ValueError("pinned dual-schema runtime digest mismatch")
    checked_blob(a.archive, ARCHIVE_BLOB)
    checked_blob(a.table, TABLE_BLOB)
    return json.loads(checked_blob(a.fixture, FIXTURE_BLOB))


def load_pilot(a):
    sys.path.insert(0, str(a.runtime.resolve()))
    from core import Coordinator, LocalFileBackend, validate_v7
    base = verify_inputs(a)
    validate_v7(base)
    return Coordinator, LocalFileBackend, validate_v7, base


def handle_worker(a):
    if not re.fullmatch(r"w[0-9]+", a.worker):
        raise ValueError("worker identity must be local and bounded")
    if a.root.resolve().parent != Path(tempfile.gettempdir()).resolve() or not a.root.name.startswith("dot-shared-v7-"):
        raise ValueError("worker requires isolated temporary fixture")
    shared = a.root / "synthetic-v7-state.json"
    if not shared.is_file() or shared.is_symlink():
        raise ValueError("shared state missing; refusing bootstrap")
    Coordinator, LocalFileBackend, _, _ = load_pilot(a)
    from core import DispatchNeedsReconciliation, ReservationConflict

    store = LocalFileBackend(shared)
    core = Coordinator(store)
    adapter = ArchivedAdapter(a.archive)
    origin = hashlib.sha256((file_hash(a.archive) + ":" + file_hash(a.table)).encode()).hexdigest()
    scope = f"table1/{CODE}/{PERIOD}"
    plan = f"DOT-SYNTH-{origin}"
    try:
        core.reserve("dot", plan, scope, ["Evaluate one archived fuel candidate"],
                     source=origin, started_at="2026-12-18T10:14:00Z")
    except ReservationConflict:
        state = store.load().value
        current = state["reservations_v7"]["plans"]["dot"]
        if not current or current["id"] != plan or current["scope"] != scope or state["reservation_origins"].get(plan) != origin:
            raise

    def evaluate(intent):
        dest = a.root / a.worker
        receipt = dest / "dispatch.json"
        summary = dispatch(adapter, table_path=a.table, lineage_path=None,
                           output_dir=dest / "out", evidence_dir=dest / "evidence",
                           artifact_path=receipt, max_candidates=1, max_retries=0)
        if summary["status"] != "blocked" or adapter.fetches != 1 or (dest / "out").exists():
            raise AssertionError("archive must be verified without admission")
        if a.crash:
            os._exit(73)  # process exit after a local effect but before coordinator acknowledgment
        return "sha256:" + file_hash(receipt)

    try:
        intent, ref = core.dispatch_once(plan, evaluate)
        print(json.dumps({"outcome": "evaluated", "intent": intent, "ref": ref, "fetches": adapter.fetches}))
    except DispatchNeedsReconciliation:
        state = store.load().value
        intent = state["intent_by_reservation"][plan]
        prior = state["dispatch_intents"][intent]
        if adapter.fetches or (a.root / a.worker).exists():
            raise AssertionError("duplicate worker created effects")
        print(json.dumps({"outcome": prior["state"], "intent": intent, "ref": prior.get("run_ref"), "fetches": 0}))


def run(a):
    _, LocalFileBackend, validate_v7, base = load_pilot(a)
    initial_table = file_hash(a.table)
    base["plans"]["dot"] = None
    base["participant_policy"]["active"].append("dot")
    validate_v7(base)
    worker_cmd = [sys.executable, "-B", str(Path(__file__).resolve()), str(a.runtime.resolve()),
                  str(a.fixture.resolve()), str(a.archive.resolve()), str(a.table.resolve())]
    for mode in ("parallel", "crash"):
        with tempfile.TemporaryDirectory(prefix="dot-shared-v7-") as tmp:
            root = Path(tmp)
            fixture = root / "synthetic-fixture.json"
            fixture.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
            store = LocalFileBackend.from_fixture(fixture, root / "synthetic-v7-state.json")
            command = worker_cmd + ["--root", tmp]
            if mode == "parallel":
                ps = [subprocess.Popen(command + ["--worker", "w" + str(n)],
                                       stdout=subprocess.PIPE, text=True) for n in range(6)]
                results = []
                for p in ps:
                    stdout, _ = p.communicate(timeout=20)
                    if p.returncode != 0:
                        raise AssertionError("worker failed")
                    results.append(json.loads(stdout))
                winners = [row for row in results if row["outcome"] == "evaluated"]
                if len(winners) != 1 or sum(row["fetches"] for row in results) != 1 or len({row["intent"] for row in results}) != 1:
                    raise AssertionError(results)
                replay = json.loads(subprocess.check_output(command + ["--worker", "w99"], text=True, timeout=20))
                if replay["outcome"] != "dispatched" or replay["fetches"] or replay["ref"] != winners[0]["ref"]:
                    raise AssertionError(replay)
                print("PASS six independent same-host workers: 1 archived evaluation, 5 zero-effect refusals; replay reused digest")
            else:
                result = subprocess.run(command + ["--worker", "w0", "--crash"], timeout=20)
                if result.returncode != 73 or not (root / "w0/dispatch.json").is_file():
                    raise AssertionError("expected worker exit after isolated receipt")
                replay = json.loads(subprocess.check_output(command + ["--worker", "w1"], text=True, timeout=20))
                if replay["outcome"] != "in_flight" or replay["fetches"]:
                    raise AssertionError(replay)
                print("PASS hard worker exit: preserved incomplete intent and blocked a fresh worker before any fetch")
            after = store.load().value["reservations_v7"]
            if after["plans"]["android"] != base["plans"]["android"] or after["history"] != base["history"]:
                raise AssertionError("existing Android slot or history changed")
    if file_hash(a.table) != initial_table:
        raise AssertionError("canonical input changed")
    print("PASS pinned legacy fixture; extended only in temp, Android slot preserved, canonical table unchanged")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("runtime", type=Path)
    p.add_argument("fixture", type=Path)
    p.add_argument("archive", type=Path)
    p.add_argument("table", type=Path)
    p.add_argument("--root", type=Path)
    p.add_argument("--worker")
    p.add_argument("--crash", action="store_true")
    a = p.parse_args()
    if a.worker:
        handle_worker(a)
    else:
        run(a)
