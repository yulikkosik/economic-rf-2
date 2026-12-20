"""Run real competing CLIs on a disposable DB; no actual sender exists."""
import json
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import sys

script = Path(__file__).with_name("claim_dot_wake.py")
revision = "a" * 40
task_id = "DOT-DURABLE-01"
occurrence = "fixture-occurrence"
identity = {"id": task_id, "revision": revision, "recipient": "dot", "scope": "notify_approved_dot_task"}
request = dict(task=dict(identity, status="ready"), generation=1,
               scheduler=dict(occurrence_id=occurrence, authenticated=True),
               approval=dict(identity, generation=1, independently_approved=True),
               rate=dict(occurrence_id=occurrence, recipient="dot", policy="normal", decision="allowed"))


def verified(output):
    record = json.loads(output)
    assert record["sent"] is record["runtime_verified"] is record["launch_authorized"] is False
    return record


with TemporaryDirectory() as folder:
    db = str(Path(folder) / "fixture.sqlite3")

    def cmd(action):
        return [sys.executable, "-I", "-B", str(script), action, "--db", db]

    def run(action, payload, want, rc=0):
        p = subprocess.run(cmd(action), input=json.dumps(payload), text=True,
                           capture_output=True, timeout=8)
        assert p.returncode == rc and not p.stderr, (want, p.stdout, p.stderr)
        result = verified(p.stdout)
        assert result["result"] == want, (want, result)
        return result

    processes = [subprocess.Popen(cmd("claim"), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) for _ in range(2)]
    assert processes[0].pid != processes[1].pid
    for p in processes:
        p.stdin.write(json.dumps(request))
        p.stdin.close()
        p.stdin = None
    results = []
    for p in processes:
        out, err = p.communicate(timeout=8)
        assert not err
        record = verified(out)
        assert p.returncode == (0 if record["result"] == "claimed_fixture_only" else 2)
        results.append(record)
    assert {r["result"] for r in results} == {"claimed_fixture_only", "hold_claimed"}
    claim = next(r["fixture_claim_id"] for r in results if r["result"] == "claimed_fixture_only")
    print("PASS two distinct competing processes produce exactly one durable claimant")

    def read_rows():
        with sqlite3.connect("file:" + db + "?mode=ro", uri=True) as conn:
            return conn.execute("SELECT generation,revision,state,receipt_id FROM claims ORDER BY generation").fetchall()

    assert read_rows() == [(1, revision, "claimed", None)]
    changed = dict(identity, revision="b" * 40)
    run("claim", dict(request, task=dict(changed, status="ready"),
                      approval=dict(changed, generation=1, independently_approved=True)), "revision_conflict", 2)
    run("claim", dict(request, generation=2), "invalid_generation", 2)
    run("claim", request, "hold_claimed", 2)
    print("PASS fresh process cannot reclaim; changed revision in same generation conflicts")
    receipt = dict(claim_id=claim, recipient="dot", task_id=task_id, generation=1,
                   revision=revision, occurrence_id=occurrence, repository="yulikkosik/economic-rf-2",
                   pull_number=63, body="DOT-WAKE " + task_id, mock_receipt_id="MOCK-receipt-1")
    run("reconcile", receipt, "receipt_not_eligible", 2)
    run("mark-unknown", {"claim_id": claim}, "marked_unknown")
    run("claim", request, "hold_outcome_unknown", 2)
    assert read_rows() == [(1, revision, "outcome_unknown", None)]
    for update in ({"body": "DOT-WAKE DOT-OTHER"}, {"revision": "b" * 40}, {"generation": 2},
                   {"occurrence_id": "wrong"}, {"pull_number": 64}, {"mock_receipt_id": "real-123"}):
        run("reconcile", dict(receipt, **update), "receipt_mismatch", 2)
    assert read_rows() == [(1, revision, "outcome_unknown", None)]
    print("PASS unknown outcome remains blocked across processes; six mismatched receipts refused")
    run("reconcile", receipt, "reconciled_mock_only")
    run("reconcile", receipt, "already_reconciled")
    run("reconcile", dict(receipt, mock_receipt_id="MOCK-other"), "receipt_mismatch", 2)
    run("claim", request, "hold_reconciled", 2)
    assert read_rows() == [(1, revision, "reconciled", "MOCK-receipt-1")]
    run("claim", dict(request, generation=2, approval=dict(request["approval"], generation=2)), "claimed_fixture_only")
    assert read_rows() == [(1, revision, "reconciled", "MOCK-receipt-1"), (2, revision, "claimed", None)]
    print("PASS exact mock receipt persists across processes with no resend; new generation requires separate binding")
