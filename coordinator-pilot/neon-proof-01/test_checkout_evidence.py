from copy import deepcopy
from hashlib import sha256
from checkout_evidence import PATH, verify_pair

b=b"synthetic probe"
def receipt(role, run, job, eid):
    return dict(role=role, run_id=run, attempt=1, job_id=job, evidence_id=eid*64,
                checkout_sha="a"*40, path=PATH, file_bytes=b)
pair=[receipt("writer",5,6,"1"),receipt("verifier",9,7,"2")]
pins={p["role"]:dict(p,file_sha256=sha256(b).hexdigest()) for p in pair}
n=0
def check(got, want):
    global n
    assert got == {"accepted": want, "runtime_verified": False}, got
    n+=1

used=set()
check(verify_pair(pins,pair,used),True)
check(verify_pair(pins,pair,used),False)
check(verify_pair(pins,pair[::-1],set()),True)
for k,v in [("run_id",9),("attempt",3),("job_id",7),("attempt",True),
            ("checkout_sha","b"*40),("checkout_sha",None),("path","other/probe.py"),
            ("path","../"+PATH),("file_bytes",b"modified"),("file_bytes",None),
            ("role","verifier"),("role",[]),("evidence_id","2"*64),("evidence_id","")]:
    x=deepcopy(pair); x[0][k]=v
    scratch=set()
    check(verify_pair(pins,x,scratch),False)
    assert not scratch
x=deepcopy(pair)
x[0]["head_sha"]=x[0].pop("checkout_sha")
check(verify_pair(pins,x,set()),False)
x=deepcopy(pair); x[0]["role"],x[1]["role"]=x[1]["role"],x[0]["role"]
check(verify_pair(pins,x,set()),False)
x=deepcopy(pair); x[0]["evidence_id"]="3"*64
check(verify_pair(pins,x,used),False)
check(verify_pair(pins,pair[:1],set()),False)
check(verify_pair({},pair,set()),False)
def deny_without_consuming(expected, observed):
    unrelated={("job",99,1,99), ("evidence","f"*64)}
    before=unrelated.copy()
    check(verify_pair(expected, observed, unrelated),False)
    assert unrelated == before  # even if the second role invalidates the pair
    assert verify_pair(pins,pair,unrelated)["accepted"] is True

for field in ("run_id", "job_id"):
    # An attacker-controlled or wrongly approved pair that agrees internally
    # still must never demonstrate independence from one shared native ID.
    observed=deepcopy(pair); observed[1][field]=observed[0][field]
    expected=deepcopy(pins); expected["verifier"][field]=observed[0][field]
    deny_without_consuming(expected, observed)

for val in (2, True, 1.0, "1"):
    for role in ("writer", "verifier"):
        expected=deepcopy(pins); expected[role]["attempt"]=val
        observed=deepcopy(pair); observed[0 if role == "writer" else 1]["attempt"]=val
        deny_without_consuming(expected, observed)

for val in (2, True, 1.0, "1"):
    expected=deepcopy(pins); expected["verifier"]["attempt"]=val
    deny_without_consuming(expected, pair)

print(f"{n}/{n} synthetic cases passed; refusals preserve used, runtime_verified=False")
