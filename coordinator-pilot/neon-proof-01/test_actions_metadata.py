"""Run the actual offline CLI with independent fixtures and sanitized metadata."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

REPO = "yulikkosik/economic-rf-2"
BRANCH = "dot/neon-proof-run-01"
expected = {
    "writer": dict(run_id=10001, run_attempt=1, job_id=20001, head_sha="a"*40),
    "verifier": dict(run_id=10002, run_attempt=1, job_id=20002, head_sha="b"*40),
}


def shape(role, approved):
    run = dict(repository=REPO, head_repository=REPO, id=approved["run_id"], run_attempt=approved["run_attempt"],
               head_sha=approved["head_sha"], head_branch=BRANCH, event="push", status="completed",
               conclusion="success", path=f".github/workflows/neon-proof-{role}-01.yml")
    job = dict(id=approved["job_id"], run_id=approved["run_id"], head_sha=approved["head_sha"], name=role,
               status="completed", conclusion="success",
               run_url=f"https://api.github.com/repos/{REPO}/actions/runs/{approved['run_id']}")
    return dict(run=run, job=job,
                attempt_job_source=dict(repository=REPO, run_id=approved["run_id"], run_attempt=approved["run_attempt"]))


source = {role: shape(role, approved) for role, approved in expected.items()}
cases = [("exact separate attempts", source, expected, None)]
for role in expected:
    for box, field, value, reason in [
        ("run","repository","wrong/repo","repository"),
        ("run","head_repository","wrong/repo","repository"),
        ("run","head_sha","c"*40,"head_sha"),
        ("job","head_sha","c"*40,"head_sha"),
        ("run","id",9000,"run_id"),
        ("job","run_id",9000,"run_id"),
        ("run","run_attempt",2,"attempt"),
        ("attempt_job_source","run_attempt",2,"attempt"),
        ("attempt_job_source","repository","wrong/repo","repository"),
        ("job","id",9000,"job_binding"),
        ("job","name","other","job_binding"),
        ("job","run_url","https://example.invalid","job_binding"),
        ("run","path",".github/workflows/other.yml","workflow_scope"),
        ("run","status","in_progress","not_completed_success"),
        ("job","status","queued","not_completed_success"),
        ("run","conclusion","failure","not_completed_success"),
        ("job","conclusion","cancelled","not_completed_success"),
    ]:
        bad=copy.deepcopy(source)
        bad[role][box][field]=value
        cases.append((f"{role} {box}.{field}",bad,expected,role+"_"+reason))
bad=copy.deepcopy(source)
del bad["writer"]["attempt_job_source"]["run_attempt"]
cases.append(("missing source attempt",bad,expected,"writer_attempt_source_shape"))
bad=copy.deepcopy(source)
bad["writer"]["run"]["head_sha"]=bad["writer"]["job"]["head_sha"]="c"*40
cases.append(("matching but independently unapproved SHA",bad,expected,"writer_head_sha"))
wrong=copy.deepcopy(expected)
wrong["verifier"]["run_id"]=wrong["writer"]["run_id"]
bad={role:shape(role,value) for role,value in wrong.items()}
cases.append(("distinct runs mandatory",bad,wrong,"roles_reuse_run_id"))
cases.append(("duplicate input key",'{"writer":null,'+json.dumps(source)[1:],expected,"malformed_input"))

with tempfile.TemporaryDirectory() as tmp:
    contract=Path(tmp)/"expected.json"
    cli=Path(__file__).with_name("validate_actions_metadata.py")
    for label, gh, approved, why in cases:
        contract.write_text(json.dumps(approved),encoding="utf-8")
        p=subprocess.run([sys.executable,"-I","-B",str(cli),"--expected",str(contract)],
                         input=gh if isinstance(gh,str) else json.dumps(gh),capture_output=True,text=True,timeout=5)
        known={"runtime_verified":False,"neon_identity_verified":False}
        if why is None:
            want=dict(known,result="offline_github_metadata_consistent",github=expected)
        else:
            want=dict(known,result="denied",reason=why)
        assert p.returncode==(0 if why is None else 2) and not p.stderr and json.loads(p.stdout)==want, (label,p)
        print("PASS",label)
print(f"PASS {len(cases)} exact local CLI paths; no status, sources or Neon identity attested")
