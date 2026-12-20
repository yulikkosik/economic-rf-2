"""Offline SQLite claim fixture. Use only a disposable local DB; never sends."""
import argparse
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import uuid

spec = importlib.util.spec_from_file_location("planner", Path(__file__).with_name("plan_dot_wake.py"))
planner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)
exact, token = planner.exact, planner.token
TARGET = {"repository": "yulikkosik/economic-rf-2", "pull_number": 63}


def claim(db, request):
    if not exact(request, "task scheduler approval rate generation"):
        return "invalid_request", None
    generation, approval = request["generation"], request["approval"]
    if (type(generation) is not int or not 1 <= generation <= 999999
            or not exact(approval, "id revision recipient scope independently_approved generation")
            or type(approval["generation"]) is not int or approval["generation"] != generation):
        return "invalid_generation", None
    task, scheduler = request["task"], request["scheduler"]
    if not exact(task, "id revision recipient scope status") or not exact(scheduler, "occurrence_id authenticated"):
        return "invalid_request", None
    fresh = uuid.uuid4().hex
    bound = {key: task[key] for key in ("id", "revision", "recipient", "scope")}
    simulated_claim = dict(bound, occurrence_id=scheduler["occurrence_id"], claim_id=fresh,
                           durable=True, state="newly_acquired")
    plan = planner.plan(dict(task=task, scheduler=scheduler, rate=request["rate"], claim=simulated_claim,
                             approval={k: v for k, v in approval.items() if k != "generation"}))
    if plan is None:
        return "planner_refused", None
    key = (task["recipient"], task["id"], generation)
    previous = db.execute("SELECT revision,state FROM claims WHERE recipient=? AND task_id=? AND generation=?",
                          key).fetchone()
    if previous is not None:
        if previous[0] != task["revision"]:
            return "revision_conflict", None
        return "hold_" + previous[1], None
    db.execute("INSERT INTO claims VALUES (?,?,?,?,?,?,?,NULL)",
               (*key, task["revision"], scheduler["occurrence_id"], fresh, "claimed"))
    return "claimed_fixture_only", fresh


def update(db, action, request):
    fields = "claim_id" if action == "mark-unknown" else (
        "claim_id recipient task_id generation revision occurrence_id repository pull_number body mock_receipt_id")
    if not exact(request, fields) or not token(request["claim_id"], r"[a-f0-9]{32}"):
        return "invalid_request", None
    row = db.execute(
        "SELECT recipient,task_id,generation,revision,occurrence,state,receipt_id FROM claims WHERE claim_id=?",
        (request["claim_id"],)).fetchone()
    if row is None:
        return "absent_claim", None
    recipient, task_id, generation, revision, occurrence, state, receipt = row
    if action == "mark-unknown":
        if state == "claimed":
            db.execute("UPDATE claims SET state='outcome_unknown' WHERE claim_id=?", (request["claim_id"],))
            return "marked_unknown", None
        return "hold_" + state, None
    expected = dict(TARGET, recipient=recipient, task_id=task_id, generation=generation,
                    revision=revision, occurrence_id=occurrence, body="DOT-WAKE " + task_id)
    mock = request["mock_receipt_id"]
    if (any(type(request[k]) is not type(v) or request[k] != v for k, v in expected.items())
            or not token(mock, r"MOCK-[A-Za-z0-9_-]{1,64}")):
        return "receipt_mismatch", None
    if state == "reconciled":
        return ("already_reconciled" if receipt == mock else "receipt_mismatch"), None
    if state != "outcome_unknown":
        return "receipt_not_eligible", None
    if db.execute("SELECT 1 FROM claims WHERE receipt_id=?", (mock,)).fetchone():
        return "receipt_mismatch", None
    db.execute("UPDATE claims SET state='reconciled',receipt_id=? WHERE claim_id=?", (mock, request["claim_id"]))
    return "reconciled_mock_only", None


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("claim", "mark-unknown", "reconcile"))
    cli.add_argument("--db", required=True)
    args = cli.parse_args()
    handle = None
    try:
        raw = sys.stdin.buffer.read(4097)
        if not 0 < len(raw) <= 4096:
            raise ValueError("invalid input")
        request = json.loads(raw.decode("utf-8"), object_pairs_hook=planner.unique)
        with sqlite3.connect(args.db, timeout=5, isolation_level=None) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS claims (
                recipient TEXT, task_id TEXT, generation INTEGER, revision TEXT, occurrence TEXT,
                claim_id TEXT UNIQUE, state TEXT CHECK(state IN ('claimed','outcome_unknown','reconciled')),
                receipt_id TEXT UNIQUE, PRIMARY KEY(recipient,task_id,generation)
            )""")
            result, handle = claim(db, request) if args.action == "claim" else update(db, args.action, request)
            db.commit()
    except (OSError, ValueError, RecursionError, sqlite3.Error):
        result, handle = "denied_or_storage_unknown", None
    report = {"result": result, "sent": False, "runtime_verified": False, "launch_authorized": False}
    if handle is not None:
        report["fixture_claim_id"] = handle
    print(json.dumps(report, sort_keys=True))
    return 0 if result in ("claimed_fixture_only", "marked_unknown", "reconciled_mock_only",
                           "already_reconciled") else 2


if __name__ == "__main__":
    raise SystemExit(main())
