from copy import deepcopy
from hashlib import sha256
from checkout_evidence import PATH, verify_pair

b=b"synthetic probe"
def receipt(role, job, eid):
    return dict(role=role, run_id=5, attempt=2, job_id=job, evidence_id=eid*64,
                checkout_sha="a"*40, path=PATH, file_bytes=b)
pair=[receipt("writer",6,"1"),receipt("verifier",7,"2")]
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
print(f"{n}/{n} synthetic cases passed")
