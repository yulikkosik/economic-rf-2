"""Incremental dispatcher: bounded queue, validated checkpoints, no core admissions."""
import hashlib,json,os,pathlib,subprocess,sys,time,shutil
from datetime import datetime,timezone
import pipeline as legacy
ROOT=pathlib.Path("data/dispatcher")
STATE=ROOT/"incremental_state.json"
VERSION="incremental-v1"
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def key(paths):
    return hashlib.sha256(json.dumps([(str(p),digest(p)) for p in paths],sort_keys=True).encode()).hexdigest()
def load():
    if not STATE.exists():return {}
    obj=json.loads(STATE.read_text())
    if obj.get("version")!=VERSION:raise ValueError("checkpoint version")
    return obj["tasks"]
def verify(entry,task):
    path=ROOT/"runs"/entry["run"]/task
    if not re.fullmatch(r"\d+-\d+",entry["run"]):raise ValueError("invalid checkpoint")
    m=json.loads((path/"manifest.json").read_text())
    if m["task"]!=task or m!=entry["manifest"]:raise ValueError("checkpoint manifest mismatch")
    for name,h in m["files"].items():
        if pathlib.Path(name).name!=name or digest(path/name)!=h:raise ValueError("checkpoint file mismatch")
    return m
import re
def inventory():
    grid,rows=legacy.core()
    script=[pathlib.Path(__file__),pathlib.Path(legacy.__file__)]
    if len(set(grid)) != len(grid):
        raise ValueError("duplicate period")
    implementation = key(script)
    tasks={}
    for r in rows:
        # audit() uses the ordered grid and this indicator only. core() still
        # validates the entire table before any checkpoint can be reused.
        if None in r or None in r.values():
            raise ValueError("table row width")
        if not 0 <= int(r["confirmed"]) <= int(r["filled"]) <= int(r["expected"]):
            raise ValueError("coverage bounds")
        ck = hashlib.sha256(json.dumps([implementation, grid, r], sort_keys=True).encode()).hexdigest()
        tasks["audit_"+r["code"]]={"key":ck,"priority":int(r["expected"])-int(r["filled"]),"ttl":0}
    for name,(_,codes,kind) in legacy.SOURCES.items():
        gap=sum(int(r["expected"])-int(r["filled"]) for r in rows if r["code"] in codes)
        if gap:
            # Source cache identity depends on the extractor implementation and
            # source definition, not on orchestration/reporting code. Otherwise
            # every dispatcher edit invalidates all 12 source checkpoints.
            source_fingerprint=hashlib.sha256(
                (digest(pathlib.Path(legacy.__file__))+"|"+name+"|"+
                 legacy.SOURCES[name][0]+"|"+kind).encode()
            ).hexdigest()
            tasks["source_"+name]={"key":source_fingerprint,"priority":gap,
                                  "ttl":86400}
    for task,inputs,priority in [("trade_candidates",[legacy.CORE,legacy.CENSUS],366),("aux_diagnostics",[legacy.AUX],200),("registry_audit",[pathlib.Path("data/data_sources_registry.csv")],100)]:
        tasks[task]={"key":key(script+inputs),"priority":priority,"ttl":0}
    return tasks
def make_plan(now,force=False):
    state=load(); inv=inventory(); pending=[]; cached=[]; deferred=[]
    for task,meta in inv.items():
        e=state.get(task)
        if force or not e or e["key"]!=meta["key"]:
            pending.append(task);continue
        try:m=verify(e,task)
        except (OSError,ValueError,KeyError):
            pending.append(task);continue
        age=max(0,now-e["checked_at"])
        if m["status"]=="failed":
            delay=min(14400,1800*2**min(3,max(0,e.get("failures",1)-1)))
            (pending if age>=delay else deferred).append(task)
        elif meta["ttl"] and age>=meta["ttl"]:pending.append(task)
        else:cached.append(task)
    pending.sort(key=lambda t:(-inv[t]["priority"],t))
    groups=[]
    for task in pending:
        if task.startswith("source_"):groups.append({"id":task,"tasks":[task]})
    local=[t for t in pending if not t.startswith("source_")]
    for i in range(0,len(local),14):groups.append({"id":"local_"+str(i//14),"tasks":local[i:i+14]})
    return {"now":now,"inventory":inv,"pending":pending,"cached":cached,"deferred":deferred,"matrix":{"include":groups}}
def work(tasks):
    if not isinstance(tasks,list) or not tasks:raise ValueError("empty batch")
    for task in tasks:
        if not re.fullmatch(r"[A-Za-z0-9_]+",task):raise ValueError("task")
        r=subprocess.run([sys.executable,str(pathlib.Path(legacy.__file__)),task],check=False)
        path=pathlib.Path("dispatch-output")/task/"manifest.json"
        if not path.is_file():raise RuntimeError("missing task manifest: "+task)
        m=json.loads(path.read_text())
        if r.returncode and m["status"]!="failed":raise RuntimeError("unexpected exit")
def collect(plan):
    state=load();inv=inventory()
    if inv!=plan["inventory"]:raise ValueError("input changed between plan and collect")
    run=os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]
    if not re.fullmatch(r"\d+-\d+",run):raise ValueError("run")
    out=ROOT/"runs"/run;out.mkdir(parents=True)
    received={}
    for path in pathlib.Path("collected").glob("*/*/manifest.json"):
        m=json.loads(path.read_text());task=m["task"]
        if task not in plan["pending"] or task in received or path.parent.name!=task:raise ValueError("unexpected or duplicate task")
        for name,h in m["files"].items():
            if pathlib.Path(name).name!=name or digest(path.parent/name)!=h:raise ValueError("artifact hash mismatch")
        shutil.copytree(path.parent,out/task);received[task]=m
    if set(received)!=set(plan["pending"]):raise ValueError("incomplete matrix")
    for task,m in received.items():
        prev=state.get(task,{})
        state[task]={"key":inv[task]["key"],"run":run,"checked_at":int(time.time()),"manifest":m,
                     "failures":(prev.get("failures",0)+1 if prev.get("key")==inv[task]["key"] else 1) if m["status"]=="failed" else 0}
    state={t:e for t,e in state.items() if t in inv}
    audits=[]
    for task,e in state.items():
        if task.startswith("audit_") and e["key"]==inv[task]["key"]:
            m=verify(e,task)
            if m["status"]=="audited":audits.append(m)
    if len(audits)!=38 or sum(m["expected"] for m in audits)!=6230:raise ValueError("incomplete core audit")
    legacy.write(out/"gap_priority.csv",["code","expected","filled","confirmed","missing"],[(m["code"],m["expected"],m["filled"],m["confirmed"],m["missing"]) for m in sorted(audits,key=lambda m:-m["missing"])])
    # A successful HTTP request is not a successful economic observation.
    source_manifests=[verify(e,t) for t,e in state.items()
                      if t.startswith("source_") and t in inv and e["key"]==inv[t]["key"]]
    catalog_only=[m["task"] for m in source_manifests if m.get("status")=="catalog_retrieved" and not m.get("rows")]
    extracts=[m for m in source_manifests if m.get("status")=="research_extract" and int(m.get("rows",0))>0]
    source_metrics={"catalog_only_sources":sorted(catalog_only),
                    "catalog_only_count":len(catalog_only),
                    "extracted_source_rows":sum(int(m["rows"]) for m in extracts),
                    "extracted_source_tasks":[m["task"] for m in extracts],
                    "new_core_cells":0,
                    "productivity_status":"no_new_core_admissions"}
    report={"version":VERSION,"planned_tasks":len(inv),"fresh_tasks":len(received),"cached_tasks":len(plan["cached"]),"deferred_tasks":len(plan["deferred"]),"failed_tasks":[t for t,m in received.items() if m["status"]=="failed"],"core_expected":6230,"core_filled":sum(m["filled"] for m in audits),"core_confirmed":sum(m["confirmed"] for m in audits),"core_admissions":0,"checkpoint_refs":{t:e["run"] for t,e in state.items()},"scope":"Checkpoint reuse only; no new independent data admission."}
    report.update(source_metrics)
    legacy.dump(out/"summary.json",report);legacy.dump(STATE,{"version":VERSION,"tasks":state})
    print(json.dumps(report))
if __name__=="__main__":
    cmd=sys.argv[1]
    if cmd=="plan":print(json.dumps(make_plan(int(time.time()),os.environ.get("FORCE_ALL")=="true"),separators=(",",":")))
    elif cmd=="work":work(json.loads(os.environ["TASKS"]))
    elif cmd=="collect":collect(json.loads(os.environ["PLAN"]))
    else:raise ValueError(cmd)
