"""Circuit breaker for source failures, without invalidating existing input checkpoints."""
import json,os,time
import incremental as d

def policy(error):
    s=str(error).lower()
    if any(x in s for x in ("403:","403 forbidden","certificate_verify_failed","hostname mismatch")):
        return "manual_review_required",None
    if "429:" in s or "too many requests" in s:return "rate_limit",86400
    return "normal_retry",0

def plan(now,force=False):
    p=d.make_plan(now,force);state=d.load()
    blocked=[];pending=[]
    for task in p["pending"]:
        e=state.get(task)
        if not force and task.startswith("source_") and e and e["key"]==p["inventory"][task]["key"]:
            try:m=d.verify(e,task)
            except (OSError,ValueError,KeyError):m={}
            if m.get("status")=="failed":
                reason,delay=policy(m.get("error"))
                if delay is None or (delay and now-e["checked_at"]<delay):
                    blocked.append({"task":task,"reason":reason,"retry_after_seconds":delay})
                    continue
        pending.append(task)
    wanted=set(pending)
    p["pending"]=pending
    p["matrix"]["include"]=[{"id":g["id"],"tasks":[t for t in g["tasks"] if t in wanted]} for g in p["matrix"]["include"] if any(t in wanted for t in g["tasks"])]
    p["deferred"].extend(x["task"] for x in blocked)
    p["source_circuit_breakers"]=blocked
    assert len(set(p["pending"]) & set(p["deferred"]))==0
    return p
if __name__=="__main__":
    assert policy("HTTPError 403: Forbidden")[1] is None
    assert policy("CERTIFICATE_VERIFY_FAILED")[1] is None
    assert policy("HTTPError 429: Too Many Requests")[1]==86400
    assert policy("HTTPError 503: Service Unavailable")[1]==0
    print(json.dumps(plan(int(time.time()),os.environ.get("FORCE_ALL")=="true"),separators=(",",":")))
