"""Actual CLI boundary chain; PostgreSQL parameters are formatted, not executed."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import UUID

here = Path(__file__).resolve().parent
base = here.parent / "neon-dot-wake-proposal-01"
task = {"id": "DOT-FIXTURE-01", "revision": "a" * 40, "recipient": "dot",
        "scope": "notify_approved_dot_task"}
occ = "fixture-occurrence"
digest = "b" * 64


def cli(file, record, *args):
    p = subprocess.run([sys.executable, "-I", "-B", str(file), *args], input=json.dumps(record),
                       capture_output=True, text=True, timeout=6)
    assert not p.stderr, p.stderr
    return p.returncode, json.loads(p.stdout)


with tempfile.TemporaryDirectory() as tmp:
    db = str(Path(tmp)/"fixture.sqlite3")
    request = {"task": dict(task,status="ready"), "generation": 1,
               "scheduler": {"occurrence_id": occ, "authenticated": True},
               "approval": dict(task, independently_approved=True, generation=1),
               "rate": {"recipient":"dot", "occurrence_id":occ, "policy":"normal", "decision":"allowed"}}
    rc, c = cli(base/"claim_dot_wake.py", request, "claim", "--db", db)
    assert rc == 0 and c["result"] == "claimed_fixture_only"
    handle=c["fixture_claim_id"]
    rc, unknown = cli(base/"claim_dot_wake.py", {"claim_id":handle}, "mark-unknown", "--db", db)
    assert rc == 0 and unknown["result"] == "marked_unknown"
    plan_inputs={k:v for k,v in request.items() if k!="generation"}
    plan_inputs["approval"]={k:v for k,v in plan_inputs["approval"].items() if k!="generation"}
    plan_inputs["claim"]=dict(task, occurrence_id=occ, claim_id=handle, durable=True,state="newly_acquired")
    rc, plan=cli(base/"plan_dot_wake.py", plan_inputs)
    assert rc == 0 and plan["classification"] == "synthetic_proposal_only"
    claim_uuid=str(UUID(hex=handle))
    good={"planner_output":plan, "claim":dict(recipient="dot",task_id=task["id"],generation=1,
          revision=task["revision"],approval_digest=digest,occurrence_id=occ,
          claim_uuid=claim_uuid,state="outcome_unknown")}
    pinned=dict(task_id=task["id"],generation=1,revision=task["revision"],claim_id=handle,bot_id=70,installation_id=80)
    comment=dict(repository="yulikkosik/economic-rf-2",pr=63,comment_id=42,author_id=70,body=plan["proposal"]["body"])
    good["receipt_input"]=dict(expected=pinned,evidence=dict(mode="get_reconciliation",http_status=200,complete=True,
              comments=[comment],correlations=[dict(pinned,comment_id=42,independently_verified=True)]))
    good["correlated_execution"]=dict(comment_id=42,approval_digest=digest,occurrence_id=occ,
                                      claim_uuid=claim_uuid,independently_verified=True)
    rc, proof=cli(here/"classify_receipt.py",good["receipt_input"])
    assert rc==0 and proof["fixture_comment_id"]==42
    cases=[("exact normalized parameter order",good,"fixture_parameters_only")]
    def expect(name,path,value,reason):
        obj=copy.deepcopy(good)
        cursor=obj
        for item in path[:-1]:
            cursor=cursor[item]
        cursor[path[-1]]=value
        cases.append((name,obj,reason))
    for k,v in [("generation",2),("revision","c"*40),("claim_uuid",str(UUID(int=42)))]:
        expect(k+" mismatch",["claim",k],v,"claim_receipt_binding_hold")
    expect("not yet held",["claim","state"],"claimed","claim_not_eligible_hold")
    expect("missing native digest",["claim","approval_digest"],None,"claim_schema_hold")
    expect("different independent digest",["correlated_execution","approval_digest"],"c"*64,"execution_binding_hold")
    expect("different occurrence",["correlated_execution","occurrence_id"],"other","execution_binding_hold")
    expect("unverified correlation",["correlated_execution","independently_verified"],False,"execution_binding_hold")
    expect("missing metadata",["correlated_execution"],{},"execution_binding_hold")
    expect("zero comments",["receipt_input","evidence","comments"],[],"receipt_not_uniquely_reconciled_hold")
    expect("two comments",["receipt_input","evidence","comments"],[comment,dict(comment,comment_id=43)],
           "receipt_not_uniquely_reconciled_hold")
    expect("unknown transport",["receipt_input","evidence","http_status"],0,"receipt_not_uniquely_reconciled_hold")
    expect("wrong planner body",["planner_output","proposal","body"],"DOT-WAKE DOT-OTHER","planner_binding_hold")
    for label, obj, result in cases:
        rc, out=cli(here/"adapt_wake_receipt.py",obj)
        accepted=result=="fixture_parameters_only"
        assert rc==(0 if accepted else 2), (label,out)
        expected={"result":result,"runtime_verified":False,"sent":False,"retry_authorized":False}
        if accepted:
            expected["fixture_parameters"]=["dot",task["id"],1,task["revision"],digest,occ,claim_uuid,
                   "yulikkosik/economic-rf-2",63,comment["body"],"MOCK-github-comment-42"]
        assert out==expected, (label,out)
        print("PASS",label)
    rc, persisted=cli(base/"claim_dot_wake.py", request, "claim", "--db", db)
    assert rc==2 and persisted["result"]=="hold_outcome_unknown"
    print(f"PASS {len(cases)} adapter CLI paths; prior claim remains unknown, no SQL/network/actual send")
