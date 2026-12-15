"""CircleCI scheduler. Defaults to disabled. No retry of ambiguous writes."""
import datetime as dt,json,os,sys,urllib.request,urllib.error
from pathlib import Path
BASE="https://api.github.com/repos/yulikkosik/economic-rf-2"
TARGET="economic-dispatcher-scheduled.yml"
WORKFLOWS=(TARGET,"economic-dispatcher.yml","dispatcher-watchdog.yml")
ACTIVE={"queued","in_progress","requested","waiting","pending"}
def parse(v):return dt.datetime.fromisoformat(v.replace("Z","+00:00"))
def decision(runs,now):
    if any(r["status"] in ACTIVE for r in runs):return "active_dispatcher"
    # Cooldown includes failures and cancelled attempts to avoid retry storms.
    if any((now-parse(r["created_at"])).total_seconds()<840 for r in runs):return "recent_attempt"
    return "dispatch_due"
def selftest():
    now=parse("2026-12-15T20:30:00Z")
    def run(s,t,c=None):return {"status":s,"created_at":t,"conclusion":c}
    assert decision([],now)=="dispatch_due"
    assert decision([run("in_progress","2026-12-15T19:00:00Z")],now)=="active_dispatcher"
    assert decision([run("queued","2026-12-15T19:00:00Z")],now)=="active_dispatcher"
    assert decision([run("completed","2026-12-15T20:20:00Z","success")],now)=="recent_attempt"
    assert decision([run("completed","2026-12-15T20:20:00Z","failure")],now)=="recent_attempt"
    assert decision([run("completed","2026-12-15T20:15:00Z","success")],now)=="dispatch_due"
    print("Six scheduler decision tests passed")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def main():
    selftest()
    if "--selftest" in sys.argv:return
    now=dt.datetime.now(dt.timezone.utc)
    report={"observed_utc":now.isoformat(),"dispatch_sent":False,"status":"disabled"}
    def save():
        Path(sys.argv[1]).write_text(json.dumps(report,indent=2)+"\n");print(json.dumps(report))
    if os.environ.get("CIRCLE_BRANCH")!="engie-chat-sync":report["reason"]="wrong branch";save();return
    # An owner explicitly sets a quota-reviewed expiry after confirming account plan.
    expiry=os.environ.get("ENGIE_SCHEDULER_FREE_UNTIL","")
    if os.environ.get("ENGIE_SCHEDULER_ENABLED")!="1" or not expiry:
        report["reason"]="owner has not confirmed free quota and activation";save();return
    try:valid=now<parse(expiry)
    except (ValueError,TypeError):valid=False
    if not valid:report["reason"]="free-quota authorization expired or invalid";save();return
    token=os.environ.get("ENGIE_GITHUB_DISPATCH_TOKEN")
    if not token:report["reason"]="missing dedicated dispatch token";save();return
    headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"economic-rf-circleci-scheduler"}
    opener=urllib.request.build_opener(NoRedirect())
    def api(path,body=None):
        req=urllib.request.Request(BASE+path,headers={**headers,"Content-Type":"application/json"},data=None if body is None else json.dumps(body).encode())
        with opener.open(req,timeout=10) as r:
            raw=r.read(3000001)
            if len(raw)>3000000:raise ValueError("response size")
            return r.status,json.loads(raw) if raw else None
    try:
        _,workflow=api("/actions/workflows/"+TARGET)
        if workflow["state"]!="active":report.update(status="blocked",reason="target workflow not active");save();return
        runs={}
        for name in WORKFLOWS:
            _,r=api("/actions/workflows/"+name+"/runs?per_page=30")
            for row in r["workflow_runs"]:runs[row["id"]]=row
        verdict=decision(list(runs.values()),now)
        report.update(status="guard_checked",reason=verdict)
        if verdict!="dispatch_due":save();return
        # Invoke existing default-branch entry point; no modifications to main.
        # Dispatcher itself checks out the working branch and serializes work.
        status,response=api("/actions/workflows/"+TARGET+"/dispatches",{"ref":"main"})
        if status not in (200,204):raise ValueError("unexpected dispatch response")
        report.update(status="dispatch_accepted",dispatch_sent=True,http_status=status)
        if isinstance(response,dict) and isinstance(response.get("workflow_run_id"),int):report["github_run_id"]=response["workflow_run_id"]
    except urllib.error.HTTPError as e:report.update(status="blocked",http_status=e.code,reason="API rejected request; no retry")
    except (OSError,ValueError,KeyError,TypeError) as e:report.update(status="unconfirmed",reason=type(e).__name__+"; no retry; inspect GitHub log")
    save()
if __name__=="__main__":main()
