from copy import deepcopy
from hashlib import sha256
import json
from adapt_probe_evidence import PROOF
from checkout_evidence import PATH
from bind_proof_pair import bind_pair
from validate_actions_metadata import REPO,BRANCH

def fixture(offset):
    target=dict.fromkeys(PROOF.TARGET_IDS,"test-target")
    gh=dict(expected={},github={})
    pins, snippets, sidecars, digests = {},{},{},{}
    outs=[]
    for i,role in enumerate(("writer","verifier")):
        run,job=offset+i+10,offset+i+50
        h=("a" if i==0 else "b")*40
        gh["expected"][role]=dict(run_id=run,job_id=job,run_attempt=1,head_sha=h)
        gh["github"][role]=dict(
            run=dict(repository=REPO,head_repository=REPO,id=run,run_attempt=1,head_sha=h,
                     head_branch=BRANCH,path=f".github/workflows/neon-proof-{role}-01.yml",
                     event="push",status="completed",conclusion="success"),
            job=dict(id=job,run_id=run,head_sha=h,name=role,
                     run_url=f"https://api.github.com/repos/{REPO}/actions/runs/{run}",
                     status="completed",conclusion="success"),
            attempt_job_source=dict(repository=REPO,run_id=run,run_attempt=1))
        raw=b"curated synthetic file"
        checkout=dict(role=role,run_id=run,job_id=job,attempt=1,
                      checkout_sha=PROOF.REVIEWED_SOURCE,path=PATH,file_bytes=raw,
                      evidence_id=sha256(f"{offset}:{role}".encode()).hexdigest())
        outs.append(checkout)
        pins[role]=dict(checkout,file_sha256=sha256(raw).hexdigest())
        data=dict(probe="NEON-PROOF-01",role="neon_proof_"+role,nonce_sha256="c"*64,receipt_sha256="d"*64)
        if role=="writer":
            data["committed"]=True
            summary=f"Writer control run={run}"
        else:
            data.update(rows_before=1,rows_after=1,probe_rows_before=0,probe_rows_after=0,denied_sqlstate="42501")
            summary=f"Independent verifier run={run}; approved writer control run={run-1}"
        snippets[role]=(json.dumps(data)+"\n"+summary+"\n").encode()
        digests[role]=sha256(snippets[role]).hexdigest()
        sidecars[role]=dict(target,run_id=str(run),conclusion="success",source_sha=PROOF.REVIEWED_SOURCE,
                            backend="fixture",role=data["role"],step_excerpt_sha256=digests[role])
    return [gh,pins,outs,snippets,sidecars,digests,target]

used={("unrelated",)}
first=fixture(0)
second=fixture(100)
assert bind_pair(*first,used)=={"accepted":True,"runtime_verified":False}
assert bind_pair(*second,used)=={"accepted":True,"runtime_verified":False}
def rejects(data, stash=None):
    if stash is None:
        stash={("marker",)}
    snapshot=stash.copy()
    assert bind_pair(*data,stash)=={"accepted":False,"runtime_verified":False}
    assert stash==snapshot
rejects(first,used)
for k in (0,1,2,3,4,5):
    x=deepcopy(first); x[k]=second[k]; rejects(x)
x=deepcopy(first);x[4]["writer"]["source_sha"]=x[0]["expected"]["writer"]["head_sha"];rejects(x)
x=deepcopy(first);x[4]["verifier"]["role"]="neon_proof_writer";rejects(x)
x=deepcopy(first);x[3]["verifier"]+=b" ";rejects(x)
x=deepcopy(first);x[6]["neon_branch_id"]="other";rejects(x)
x=deepcopy(first);x[3]["verifier"]=x[3]["verifier"].replace(b"run=10",b"run=20")
x[5]["verifier"]=sha256(x[3]["verifier"]).hexdigest()
x[4]["verifier"]["step_excerpt_sha256"]=x[5]["verifier"];rejects(x)
x=deepcopy(first); x[0]['github']['writer']['run']['id']=110; rejects(x)
x=deepcopy(first); x[1]['writer']=second[1]['writer']; rejects(x)
x=deepcopy(first); x[2][1]=second[2][1]; rejects(x)
x=deepcopy(first); x[3]['writer']=second[3]['writer']; rejects(x)
x=deepcopy(first); x[4]['verifier']=second[4]['verifier']; rejects(x)
x=deepcopy(first); x[5]['writer']=second[5]['writer']; rejects(x)
x=deepcopy(first); x[2][0]['evidence_id']=second[2][0]['evidence_id']; rejects(x)
x=deepcopy(first); x[2][1]['evidence_id']=second[2][1]['evidence_id']; rejects(x)
x=deepcopy(first); x[2][0]['attempt']=True; rejects(x)
for role in ("writer","verifier"):
    x=deepcopy(first); del x[1][role]["evidence_id"]; rejects(x)
print("Synthetic binding checks passed; runtime_verified=False")
