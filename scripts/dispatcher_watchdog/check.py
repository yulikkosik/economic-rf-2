"""Fail-closed reserve dispatch decision; read-only GitHub API."""
import datetime as dt,json,os,sys,urllib.request
from pathlib import Path
FILES=("economic-dispatcher-scheduled.yml","economic-dispatcher.yml","dispatcher-watchdog.yml")
ACTIVE={"queued","in_progress","requested","waiting","pending"}
def parse(v):return dt.datetime.fromisoformat(v.replace("Z","+00:00"))
def decide(runs,now,current):
    relevant=[r for r in runs if str(r["id"])!=str(current)]
    active=[r for r in relevant if r["status"] in ACTIVE]
    if active:return {"start":False,"reason":"dispatcher already active","active":len(active)}
    completed=[r for r in relevant if r["status"]=="completed" and r.get("conclusion")=="success" and r.get("path","").split("/")[-1].split("@")[0]!="dispatcher-watchdog.yml"]
    # Reserve's gate-only success is not an actual dispatch success.
    last=max((parse(r["updated_at"]) for r in completed),default=None)
    age=(now-last).total_seconds()/60 if last else None
    return {"start":age is None or age>=20,"reason":"stale successful dispatch" if age is None or age>=20 else "recent successful dispatch","age_minutes":None if age is None else round(age,2)}
def tests():
    now=parse("2026-12-15T20:16:00Z")
    def r(id,status,conclusion,updated,path=".github/workflows/economic-dispatcher-scheduled.yml"):
        return dict(id=id,status=status,conclusion=conclusion,updated_at=updated,path=path)
    assert not decide([r(1,"in_progress",None,"2026-12-15T20:00:00Z")],now,2)["start"]
    assert not decide([r(1,"completed","success","2026-12-15T20:00:00Z")],now,2)["start"]
    assert decide([r(1,"completed","success","2026-12-15T19:56:00Z")],now,2)["start"]
    assert decide([r(1,"completed","failure","2026-12-15T20:15:00Z")],now,2)["start"]
    assert decide([r(2,"in_progress",None,"2026-12-15T20:15:00Z")],now,2)["start"]
    assert decide([r(1,"completed","success","2026-12-15T20:15:00Z",".github/workflows/dispatcher-watchdog.yml")],now,2)["start"]
    print("Six reserve guard cases passed")
if __name__=="__main__":
    tests()
    if "--selftest" in sys.argv:sys.exit(0)
    repo=os.environ["GITHUB_REPOSITORY"];assert repo=="yulikkosik/economic-rf-2"
    runs={}
    for f in FILES:
        req=urllib.request.Request("https://api.github.com/repos/"+repo+"/actions/workflows/"+f+"/runs?per_page=20",headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"],"Accept":"application/vnd.github+json","User-Agent":"economic-rf-dispatch-watchdog"})
        with urllib.request.urlopen(req,timeout=15) as res:
            obj=json.load(res)
        for r in obj["workflow_runs"]:runs[r["id"]]=r
    result=decide(runs.values(),dt.datetime.now(dt.timezone.utc),os.environ["GITHUB_RUN_ID"])
    # A reserve workflow that completed a real dispatch records a dedicated artifact/job, not just a green guard.
    # Avoid more than one backup attempt in 20 minutes, including gate-only runs, while primary scheduling is delayed.
    prior=[r for r in runs.values() if str(r["id"])!=os.environ["GITHUB_RUN_ID"] and r.get("path","").split("/")[-1].split("@")[0]=="dispatcher-watchdog.yml"]
    if prior:
        age=(dt.datetime.now(dt.timezone.utc)-max(parse(r["created_at"]) for r in prior)).total_seconds()/60
        if age<20 and result["start"]:result.update(start=False,reason="reserve cooldown",reserve_age_minutes=round(age,2))
    print(json.dumps(result))
    with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("start="+str(result["start"]).lower()+"\n")
    Path("watchdog-result.json").write_text(json.dumps(result,indent=2)+"\n")
