"""Local acceptance CLI using the previous exact synthetic fixture builder."""
import base64
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from test_bind_proof_pair import fixture

# Use deterministic public placeholders, not collected live evidence.
gh,pins,checkout,snippets,sidecars,digests,target = fixture(0)
hashes = {"nonce_sha256":"c"*64, "payload_sha256":"e"*64, "receipt_sha256":"d"*64}
for role in pins:
    pins[role].pop("file_bytes")
for row in checkout:
    row["file_bytes_b64"]=base64.b64encode(row.pop("file_bytes")).decode()
policy=dict(github=gh["expected"],checkout_pins=pins,excerpt_pins=digests,target=target,current=hashes)
witness={}
for role,w in gh["expected"].items():
    login="neon_proof_"+role
    entry=dict(hashes,kind="native_db_probe",role=role,run_id=w["run_id"],job_id=w["job_id"],attempt=1,
               excerpt_sha256=digests[role],session_user=login,current_user=login)
    if role=="writer": entry.update(committed=True)
    else: entry.update(sqlstate="42501",read_write=True,rollback_observed=True,
                       rows_before=1,rows_after=1,probe_rows_before=0,probe_rows_after=0)
    witness[role]=entry
observed=dict(github=gh["github"],checkout=checkout,snippets={k:v.decode() for k,v in snippets.items()},
              sidecars=sidecars,native_witnesses=witness)
cases=[("exact current synthetic receipts",policy,observed,None)]
def mock(label,path,value,why):
    item=copy.deepcopy(observed)
    node=item
    for k in path[:-1]:
        node=node[k]
    node[path[-1]]=value
    cases.append((label,policy,item,why))
for field in hashes:
    mock("wrong current "+field,["native_witnesses","writer",field],"f"*64,"writer_current_digest_mismatch")
mock("wrong checkout",["checkout",0,"checkout_sha"],"f"*40,"upstream_pair_binding_denied")
mock("same native run",["github","verifier","run","id"],gh["expected"]["writer"]["run_id"],"upstream_pair_binding_denied")
mock("same native job",["github","verifier","job","id"],gh["expected"]["writer"]["job_id"],"upstream_pair_binding_denied")
mock("rerun",["github","verifier","run","run_attempt"],2,"upstream_pair_binding_denied")
mock("protected no-DB gate",["native_witnesses","writer","kind"],"environment_review_only","writer_native_witness_binding")
mock("wrong native login",["native_witnesses","verifier","session_user"],"postgres","verifier_native_witness_binding")
mock("uncommitted writer",["native_witnesses","writer","committed"],False,"writer_commit_unproven")
mock("missing rollback proof",["native_witnesses","verifier","rollback_observed"],False,"verifier_denial_or_rollback_unproven")
mock("read-only test not privilege proof",["native_witnesses","verifier","read_write"],False,"verifier_denial_or_rollback_unproven")
mock("wrong SQLSTATE",["native_witnesses","verifier","sqlstate"],"25006","verifier_denial_or_rollback_unproven")
mock("changed probe rows",["native_witnesses","verifier","probe_rows_after"],1,"verifier_denial_or_rollback_unproven")
mock("missing witness",["native_witnesses","verifier"],{},"verifier_native_witness_missing")
mock("bad checkout bytes",["checkout",0,"file_bytes_b64"],"@", "malformed_evidence")
with tempfile.TemporaryDirectory() as tmp:
    p,o=Path(tmp)/"policy.json",Path(tmp)/"observed.json"
    for label,policy_,observed_,why in cases:
        p.write_text(json.dumps(policy_),encoding="utf-8");o.write_text(json.dumps(observed_),encoding="utf-8")
        child=subprocess.run([sys.executable,"-E","-B",str(Path(__file__).with_name("accept_two_runs.py")),
                              "--policy",str(p),"--observed",str(o)],capture_output=True,text=True,timeout=5)
        want={"runtime_verified":False,"result":"offline_acceptance_consistent" if why is None else "hold"}
        if why is not None: want["reason"]=why
        assert child.returncode==(0 if why is None else 2) and not child.stderr and json.loads(child.stdout)==want, (label,child)
        print("PASS",label)
print(f"PASS {len(cases)} new local CLI checks; no actual test-run or Neon witness attested")
