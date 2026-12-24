"""Manually invoked wave of two distinct read-only economic tasks.
Fixed functions, bounded inputs, two workers, no remote calls or scheduler.
"""
import csv,hashlib,io,json,os,re,threading,time
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
from pathlib import Path
root=Path(__file__).resolve().parent
def utc():return datetime.now(timezone.utc).isoformat()
def src(path,expected,required):
    with path.open("rb") as stream:
        b=stream.read(2_000_001)
    if len(b)>2_000_000:raise ValueError("input too large")
    h=hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
    if h!=expected:raise ValueError("input hash mismatch")
    reader=csv.DictReader(io.StringIO(b.decode("utf-8-sig"),newline=""),strict=True)
    headers=reader.fieldnames or []
    if not headers or any(not h.strip() for h in headers) or len(headers)!=len(set(headers)):
        raise ValueError("empty or duplicate CSV header")
    if not set(required).issubset(headers):raise ValueError("required CSV header missing")
    r=list(reader)
    if any(None in q or None in q.values() for q in r):raise ValueError("input width mismatch")
    return r
def debt():
    a=src(root.parent/"reports/block0051/table1.csv","82c2148ccdb1528a6587ee73a0831d33444026b5",("code","indicator","filled","expected","confirmed"))
    pattern=re.compile(r"борг|долг|debt|debt.service|обслуговув",re.I)
    selected=[{"code":x["code"],"name":x["indicator"],"filled":x["filled"],"expected":x["expected"],"confirmed":x["confirmed"]} for x in a if pattern.search(x["code"]+" "+x["indicator"])]
    return {"matches":selected,"note":"Name/code keyword inventory only; no new debt values admitted."}
def residual():
    rows=src(root.parent/"reports/block0051/table3.csv","e089342cc41beef0d93e9f4bc068a81e69112d37",("code","actual","prediction","error_actual_minus_prediction"))
    compared=0;exact=0;max_res=Decimal(0);bad=[];empty=0;partial=[]
    for r in rows:
        fields=[r["actual"],r["prediction"],r["error_actual_minus_prediction"]]
        present=sum(bool(v.strip()) for v in fields)
        if present==0:
            empty+=1;continue
        if present!=3:
            partial.append(r["code"]);continue
        try:a,p,e=map(Decimal,fields)
        except InvalidOperation:bad.append(r["code"]);continue
        if not all(x.is_finite() for x in (a,p,e)):bad.append(r["code"]);continue
        delta=abs(a-p-e);compared+=1;exact+=delta==0;max_res=max(max_res,delta)
    return {"triples":compared,"exact_decimal_matches":exact,"nonexact":compared-exact,"max_absolute_residual":str(max_res),"invalid_numeric":bad,"empty_triples":empty,"partial_triples":partial,"note":"Nonzero residual can be rounding; no claim of invalid forecast without precision policy."}
TASKS={"W1_debt_indicator_inventory":debt,"W2_error_arithmetic":residual}
def work(id,fn):
    started=utc();t=time.thread_time();m=time.monotonic_ns()
    try:
        result=fn()
        state="HOLD" if result.get("invalid_numeric") or result.get("partial_triples") else "COMPLETE"
    except Exception as e:result={"error":type(e).__name__+": "+str(e)};state="HOLD"
    return {"id":id,"state":state,"thread_id":threading.get_native_id(),"started":started,"finished":utc(),"started_ns":m,"finished_ns":time.monotonic_ns(),"cpu_seconds":round(time.thread_time()-t,6),"result":result}
def main():
    results=[];started=utc()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(work,k,v) for k,v in TASKS.items()]
        for f in as_completed(futures):results.append(f.result())
    end=utc()
    overlap=max(r["started_ns"] for r in results)<min(r["finished_ns"] for r in results)
    report={"mode":"manual_read_only_wave","start":started,"finish":end,"pid":os.getpid(),"overlap_observed":overlap,"distinct_worker_threads":len(set(r["thread_id"] for r in results)),"tasks":results,"completed":sum(r["state"]=="COMPLETE" for r in results),"total":len(results),"note":"Local tasks only; not a remotely launched AI wave or active NeoIn2 integration."}
    print(json.dumps(report,ensure_ascii=False))
    return 0 if report["completed"]==report["total"] else 1
if __name__=="__main__":raise SystemExit(main())
