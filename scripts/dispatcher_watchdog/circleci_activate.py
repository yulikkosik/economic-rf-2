"""One explicit authorized reverse-dispatch pilot, then idempotently create the schedule only with proof."""
import os,json,pathlib,urllib.request,urllib.error,urllib.parse,time,re,datetime as dt
CIRCLE="https://circleci.com/api/v2/"
GH="https://api.github.com/repos/yulikkosik/economic-rf-2"
SLUG="gh/yulikkosik/economic-rf-2"
NAME="engie-dispatch-every-15m"
BRANCH="engie-chat-sync"
OUT=pathlib.Path("scheduler-activation");OUT.mkdir()
r={"project":SLUG,"schedule_name":NAME,"schedule_confirmed":False,"pilot_dispatch_confirmed":False,"quota_basis":{"plan":"Free","observed_credits":29971,"observed_date":"2026-12-15","next_cycle":"2027-01-15","source":"owner provided Plan Overview screenshot"}}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
opener=urllib.request.build_opener(NoRedirect())
def req(url,headers,body=None,method=None,cap=2000000):
    h={"Accept":"application/json","Content-Type":"application/json","User-Agent":"economic-rf-scheduler-activation",**headers}
    with opener.open(urllib.request.Request(url,headers=h,data=None if body is None else json.dumps(body).encode(),method=method),timeout=15) as res:
        raw=res.read(cap+1)
        assert len(raw)<=cap
        return json.loads(raw) if raw else None
def api(path,body=None):return req(CIRCLE+path,{"Circle-Token":os.environ["CIRCLECI_TOKEN"]},body)
def gh(path):return req(GH+path,{"Authorization":"Bearer "+os.environ["GH_TOKEN"],"Accept":"application/vnd.github+json"})
def save():
    (OUT/"summary.json").write_text(json.dumps(r,indent=2)+"\n")
    print(json.dumps(r))
def parse(s):return dt.datetime.fromisoformat(s.replace("Z","+00:00"))
def archive(url):
    for _ in range(5):
        u=urllib.parse.urlsplit(url);host=u.hostname or ""
        assert u.scheme=="https" and u.port in (None,443) and not u.username and not u.password
        trusted=host=="circleci.com" or host.endswith(".circle-artifacts.com")
        assert trusted or host.endswith(".amazonaws.com")
        try:return req(url,{"Circle-Token":os.environ["CIRCLECI_TOKEN"]} if trusted else {},cap=100000)
        except urllib.error.HTTPError as e:
            if e.code not in (301,302,303,307,308):raise
            url=urllib.parse.urljoin(url,e.headers["Location"])
    raise ValueError("artifact redirect limit")
def compatible(s):
    p=s.get("parameters",{});t=s.get("timetable",{})
    return p.get("branch")==BRANCH and p.get("engie_scheduler_tick") is True and t.get("per-hour")==4 and set(t.get("hours-of-day",[]))==set(range(24)) and set(t.get("days-of-week",[]))=={"MON","TUE","WED","THU","FRI","SAT","SUN"}
def list_schedule():
    obj=api("project/"+SLUG+"/schedule");assert not obj.get("next_page_token"),"incomplete schedule list"
    return [s for s in obj["items"] if s["name"]==NAME]
def main():
    assert api("project/"+SLUG)["id"]=="ce8da27b-9fa6-4c26-9593-67a22a610c31"
    existing=list_schedule()
    if existing:
        assert len(existing)==1 and compatible(existing[0]),"existing schedule differs; no modification"
        r.update(schedule_confirmed=True,schedule_id=existing[0]["id"],status="existing_schedule_verified");return
    path="/actions/workflows/economic-dispatcher-scheduled.yml/runs?per_page=20"
    prior={x["id"] for x in gh(path)["workflow_runs"]}
    p=api("project/"+SLUG+"/pipeline",{"branch":BRANCH,"parameters":{"engie_scheduler_tick":True}})
    pid=p["id"];assert re.fullmatch(r"[a-f0-9-]{36}",pid);r["pilot_pipeline_id"]=pid;save()
    w=None
    for _ in range(20):
        time.sleep(4)
        try:ws=api("pipeline/"+pid+"/workflow")["items"]
        except urllib.error.HTTPError as e:
            if e.code in (404,502,503,504):continue
            raise
        found=[x for x in ws if x["name"]=="independent_scheduler"]
        if found:
            assert len(found)==1;w=found[0];r["pilot_workflow_status"]=w["status"]
            if w["status"]=="success":break
            if w["status"] not in ("running","created","queued","on_hold"):return
    if not w or w["status"]!="success":r["status"]="pilot_not_confirmed";return
    jobs=api("workflow/"+w["id"]+"/job")["items"]
    assert len(jobs)==1 and jobs[0]["name"]=="scheduler_tick" and jobs[0]["status"]=="success"
    arts=api("project/"+SLUG+"/"+str(int(jobs[0]["job_number"]))+"/artifacts")["items"]
    art=[x for x in arts if x["path"].endswith("scheduler-tick.json")];assert len(art)==1
    pilot=archive(art[0]["url"]);r["pilot"]=pilot
    if pilot.get("status")!="dispatch_accepted" or pilot.get("dispatch_sent") is not True:r["status"]="pilot_skipped_or_blocked_no_schedule_created";return
    # Require actual new GitHub workflow_dispatch run, not just HTTP acceptance.
    found=[]
    for _ in range(10):
        time.sleep(3)
        found=[x for x in gh(path)["workflow_runs"] if x["id"] not in prior and x["event"]=="workflow_dispatch" and x["head_branch"]=="main" and parse(x["created_at"])>=parse(pilot["observed_utc"])-dt.timedelta(seconds=5)]
        if isinstance(pilot.get("github_run_id"),int):found=[x for x in found if x["id"]==pilot["github_run_id"]]
        if found:break
    if len(found)!=1:r["status"]="github_run_not_uniquely_confirmed";return
    run=found[0];r.update(pilot_dispatch_confirmed=True,github_run={"id":run["id"],"status":run["status"],"conclusion":run.get("conclusion"),"created_at":run["created_at"]})
    # Explicit user authorized 4/h on free plan. Do not create a duplicate or change other schedules.
    existing=list_schedule()
    if not existing:
        data={"name":NAME,"description":"Free-plan guarded scheduler; authorization reviewed through 2027-01-15; no paid upgrade","attribution-actor":"system","parameters":{"branch":BRANCH,"engie_scheduler_tick":True},"timetable":{"per-hour":4,"hours-of-day":list(range(24)),"days-of-week":["MON","TUE","WED","THU","FRI","SAT","SUN"]}}
        s=api("project/"+SLUG+"/schedule",data);r["create_response_id"]=s.get("id");save()
    checked=list_schedule()
    assert len(checked)==1 and compatible(checked[0]),"schedule readback mismatch"
    r.update(schedule_confirmed=True,schedule_id=checked[0]["id"],timetable=checked[0]["timetable"],status="schedule_verified")
try:main()
except urllib.error.HTTPError as e:r.update(status="blocked",http_status=e.code,reason="API rejected request; no retry of writes")
except (OSError,ValueError,KeyError,TypeError,AssertionError) as e:r.update(status="unconfirmed",reason=type(e).__name__+"; inspect receipts, do not retry writes blindly")
finally:save()
