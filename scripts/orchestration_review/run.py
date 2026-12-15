"""Independent infrastructure diagnostics. Read-only; no network acquisition."""
import json,pathlib,sys,hashlib,re
R=pathlib.Path(".");task=sys.argv[1]
def read(p):return json.loads((R/p).read_text())
def file(p):return (R/p).is_file()
def txt(p):return (R/p).read_text()
state="data/dispatcher/incremental_state.json";wf=".github/workflows/economic-dispatcher.yml"
r={"task":task,"core_admissions":0,"status":"diagnostic"}
if task=="queue":
    q=read("data/admission_queue/registry.json");r.update(approved_packages=len(q["approved"]),archived_decisions=len(q["archive"]),next_action="persistent research task queue distinct from admission queue")
elif task=="source_health":
    s=read("data/evidence_index/source_health.json");r.update(checks=s["checks"],hosts=s["hosts"],classes=s["classification_counts"],next_action="prioritize numeric datasets and documented alternative sources")
elif task=="cache":
    s=read("data/evidence_index/latest.json");r.update(input_fingerprint=s["input_sha256"],source_files=s["source_files"],next_action="content-addressed artifacts and conditional fetch validation")
elif task=="scheduling":
    s=txt(wf);r.update(workflow_call="workflow_call:" in s,has_admission_chain="reviewed_admission:" in s,next_action="measure scheduled run intervals and design authorized watchdog")
elif task=="artifact_integrity":
    s=read("data/evidence_index/latest.json");h=s["artifact_hashes"];assert all(re.fullmatch(r"[0-9a-f]{64}",v) for v in h.values());r.update(hash_count=len(h),next_action="verify artifact digests on retrieval; attest only if supported")
elif task=="parallelism":
    s=txt(wf);r.update(dispatcher_max_parallel=re.findall(r"max-parallel:\s*(\d+)",s),next_action="adaptive limits based on distinct sources and available capacity")
elif task=="handoff":
    r.update(execution_policy=file("docs/chat-history/EXECUTION-MAXIMUM.md"),team_plan=file("docs/chat-history/TWO-TEAMS.md"),next_action="versioned task reservations and result envelopes")
elif task=="recovery":
    s=read(state);failed=[k for k,v in s["tasks"].items() if v["manifest"]["status"]=="failed"];r.update(checkpoint_tasks=len(s["tasks"]),failed_tasks=failed,next_action="replay only eligible tasks; never bypass blocked sources")
else:raise ValueError(task)
out=pathlib.Path("review-output");out.mkdir();(out/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n");print(json.dumps(r,ensure_ascii=False))
