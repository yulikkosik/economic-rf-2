"""Inspect existing CircleCI OAuth project and schedules; run one approved read-only pilot."""
import os,json,pathlib,urllib.request,urllib.error,urllib.parse,time,re
token=os.environ["CIRCLECI_TOKEN"]
if not token:raise SystemExit("Missing existing CircleCI connection")
slug="gh/yulikkosik/economic-rf-2"
base="https://circleci.com/api/v2/"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
opener=urllib.request.build_opener(NoRedirect())
def api(path,body=None):
    req=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={"Circle-Token":token,"Accept":"application/json","Content-Type":"application/json"})
    with opener.open(req,timeout=20) as r:return json.loads(r.read(2000001))
out=pathlib.Path("scheduler-preflight");out.mkdir()
report={"project":slug,"recurring_schedule_created":False,"new_secret_created":False,"quota_verified":False}
project=api("project/"+slug)
assert project["id"]=="ce8da27b-9fa6-4c26-9593-67a22a610c31"
report["project_verified"]=True
try:
    schedules=api("project/"+slug+"/schedule")
    report["schedules"]=[{"name":x.get("name"),"timetable":x.get("timetable"),"branch":x.get("parameters",{}).get("branch"),"id":x.get("id")} for x in schedules.get("items",[])]
    report["schedule_list_truncated"]=bool(schedules.get("next_page_token"))
except urllib.error.HTTPError as e:report["schedule_read_http"]=e.code
try:
    insights=api("insights/"+slug+"/workflows?branch=engie-chat-sync&reporting-window=last-30-days")
    report["observed_usage_metrics"]=[{"name":x.get("name"),"metrics":{k:v for k,v in x.get("metrics",{}).items() if k in ("total_credits_used","total_runs","success_rate")}} for x in insights.get("items",[])]
except urllib.error.HTTPError as e:report["insights_read_http"]=e.code
# Insights usage is not an account balance. Do not establish any recurring schedule here.
def save():
    (out/"summary.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report))
save()
p=api("project/"+slug+"/pipeline",{"branch":"engie-chat-sync","parameters":{"engie_scheduler_probe":True}})
pid=p["id"];assert re.fullmatch(r"[a-f0-9-]{36}",pid)
report["pilot_pipeline_id"]=pid
save()
for n in range(18):
    time.sleep(5)
    try:
        ws=api("pipeline/"+pid+"/workflow")["items"]
    except urllib.error.HTTPError as e:
        if e.code in (404,502,503,504):continue
        raise
    target=[w for w in ws if w["name"]=="scheduler_readiness"]
    if target:
        w=target[0];report["pilot_workflow_status"]=w["status"]
        if w["status"]=="success":break
        if w["status"] not in ("running","created","queued","on_hold"):break
else:save();sys_exit=False
if report.get("pilot_workflow_status")=="success":
    jobs=api("workflow/"+w["id"]+"/job")["items"]
    j=next(x for x in jobs if x["name"]=="scheduler_probe")
    arts=api("project/"+slug+"/"+str(int(j["job_number"]))+"/artifacts")["items"]
    report["pilot_artifacts"]=[{"path":a["path"],"url":a["url"].split("?")[0]} for a in arts if a["path"].endswith("scheduler-probe.json")]
    # Retrieve through provider's artifact hosts without forwarding credentials to untrusted redirects.
    a=next(a for a in arts if a["path"].endswith("scheduler-probe.json"))
    url=a["url"]
    for _ in range(5):
        u=urllib.parse.urlsplit(url);host=u.hostname or ""
        assert u.scheme=="https" and u.port in (None,443) and not u.username and not u.password
        trusted=host=="circleci.com" or host.endswith(".circle-artifacts.com")
        assert trusted or host.endswith(".amazonaws.com")
        try:
            with opener.open(urllib.request.Request(url,headers={"Circle-Token":token} if trusted else {}),timeout=20) as res:raw=res.read(100001)
            assert len(raw)<=100000
            report["pilot"]=json.loads(raw)
            assert report["pilot"]["branch"]=="engie-chat-sync" and report["pilot"]["dispatch_sent"] is False
            break
        except urllib.error.HTTPError as e:
            if e.code in (301,302,303,307,308):url=urllib.parse.urljoin(url,e.headers["Location"]);continue
            report["artifact_http"]=e.code;break
save()
