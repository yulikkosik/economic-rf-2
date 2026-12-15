"""Persistent checkpoint-driven review queue. No automatic admission."""
import hashlib,json,pathlib,sys
R=pathlib.Path(".")
PACK=R/"data/evidence_packets/runs"
RESULT=R/"data/methodology_packets/runs"
WORKER=R/"scripts/methodology_packets/check.py"
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text())
def inventory():
    tasks={}
    for p in sorted(PACK.glob("*/*/passport.json")):
        r=load(p);task=r["task"]
        if not (task.startswith("crop_") or task.startswith("ons_")):continue
        parts=[p,p.parent/"observations.csv"]
        for e in r["evidence"]:
            q=R/e["path"]
            if sha(q)!=e["sha256"]:raise ValueError("source hash mismatch: "+str(q))
            parts.append(q)
        key=hashlib.sha256(json.dumps([sha(WORKER)]+[sha(q) for q in parts],separators=(",",":")).encode()).hexdigest()
        ident=task+"-"+key[:16]
        tasks[ident]={"id":ident,"task":task,"path":str(p.parent),"input_sha256":key,"priority":100 if task.startswith("crop_") else 80}
    return sorted(tasks.values(),key=lambda t:(-t["priority"],t["id"]))
def plan():
    inv=inventory();cached={}
    for p in sorted(RESULT.glob("*/*/result.json")):
        r=load(p)
        if r.get("core_admissions")!=0:raise ValueError("invalid review output")
        q=p.parent/"verified.csv"
        if q.is_file() and sha(q)==r.get("verified_sha256"):
            cached[r["id"]]=r["input_sha256"]
    pending=[t for t in inv if cached.get(t["id"])!=t["input_sha256"]]
    return {"inventory":len(inv),"cached":len(inv)-len(pending),"pending":len(pending),"matrix":{"include":pending[:256]},"remaining_after_batch":max(0,len(pending)-256),"core_admissions":0}
if __name__=="__main__":print(json.dumps(plan(),ensure_ascii=False,separators=(",",":")))
