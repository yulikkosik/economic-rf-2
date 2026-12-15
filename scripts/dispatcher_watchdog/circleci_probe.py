"""One bounded read-only CircleCI probe. No repository mutations or secret output."""
import json,os,sys,urllib.request,urllib.error,datetime
from pathlib import Path
BASE="https://api.github.com/repos/yulikkosik/economic-rf-2"
def get(path,token=None):
    headers={"Accept":"application/vnd.github+json","User-Agent":"economic-rf-scheduler-probe"}
    if token:headers["Authorization"]="Bearer "+token
    with urllib.request.urlopen(urllib.request.Request(BASE+path,headers=headers),timeout=15) as r:
        return json.load(r)
result={"source_sha":os.environ.get("CIRCLE_SHA1"),"branch":os.environ.get("CIRCLE_BRANCH"),"observed_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"mode":"read_only_probe","dispatch_sent":False}
try:
    w=get("/actions/workflows/economic-dispatcher-scheduled.yml")
    result["github_workflow"]={"state":w.get("state"),"path":w.get("path")}
    runs=get("/actions/workflows/economic-dispatcher-scheduled.yml/runs?per_page=10")["workflow_runs"]
    result["recent_runs"]=[{"status":r["status"],"conclusion":r.get("conclusion"),"created_at":r["created_at"]} for r in runs]
    result["public_read_ok"]=True
except (OSError,ValueError,KeyError) as e:
    result["public_read_ok"]=False;result["public_read_error"]=type(e).__name__
token=os.environ.get("ENGIE_GITHUB_DISPATCH_TOKEN")
result["dedicated_dispatch_token_present"]=bool(token)
if token:
    try:
        w=get("/actions/workflows/economic-dispatcher-scheduled.yml",token)
        result["authenticated_read_ok"]=w.get("state")=="active"
    except (OSError,ValueError,KeyError) as e:result["authenticated_read_ok"]=False;result["authenticated_read_error"]=type(e).__name__
# GET success is not proof of write authorization. Do not test write until quota and permissions are authorized.
result["write_permission_verified"]=False
Path(sys.argv[1]).write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps(result))
