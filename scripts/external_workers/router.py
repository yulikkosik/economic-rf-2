"""Content-addressed routing and bounded offline evidence review. No external dispatch."""
import csv,decimal,hashlib,json,os,pathlib,re,sys
BASE=pathlib.Path("data/external_workers")
CACHE=BASE/"review_cache"
SCRIPT=pathlib.Path(__file__)
def enc(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"))
def sha(x):return hashlib.sha256(x).hexdigest()
def read(p):return json.loads(p.read_text())
def need(ok,msg):
    if not ok:raise ValueError(msg)
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n")
def inventory():
    q=read(BASE/"shared_queue/plan.json"); jobs=[]
    for t in q["tasks"]:
        if t["status"]!="parsed" or not t["rows"]:continue
        for freq in (["M","Q"] if t["task"].startswith("swiss_") else ["native"]):
            item={"task":t["task"],"frequency":freq,"archive":t["archive"],"source_key":t["input_sha256"]}
            item["id"]=sha(enc([item,sha(SCRIPT.read_bytes())]).encode())
            jobs.append(item)
    return jobs
def cached(t):
    p=CACHE/(t["id"]+".json")
    if not p.is_file():return False
    r=read(p)
    return r.get("job")==t and r.get("core_admissions")==0 and r.get("status")=="reviewed_candidate"
def capacity(remaining,credits_per_job,max_jobs=30,reserve=1000):
    if remaining is None:return 0
    need(isinstance(remaining,int) and remaining>=0 and credits_per_job>0,"budget inputs")
    return min(max_jobs,max(0,(remaining-reserve)//credits_per_job))
def plan():
    inv=inventory();pending=[t for t in inv if not cached(t)]
    return {"inventory":len(inv),"cached":len(inv)-len(pending),"pending":len(pending),"matrix":{"include":pending[:16]},"github_parallel_ceiling":16,"circleci_parallel_ceiling":30,"circleci_allowed_jobs":capacity(None,10),"external_dispatch":False,"budget_reason":"No fresh verified remaining-credit snapshot; external routing disabled","core_admissions":0}
def work(t,out):
    need(t in inventory(),"unplanned task")
    p=pathlib.Path(t["archive"]);s=read(p)
    r=next(x["result"] for x in s["results"] if x["task"]==t["task"])
    expected=sha(enc({"task":t["task"],"source":r.get("source",{}).get("sha256"),"rows":r["rows"]}).encode())
    need(expected==t["source_key"],"archive changed")
    rows=r["rows"];observations=[];warnings=[]
    if t["frequency"] in ("M","Q"):
        for row in rows:
            n=int(row["period"])
            if (n<=12)!=(t["frequency"]=="M"):continue
            v=decimal.Decimal(row["Nominal_Value"])
            need(v.is_finite() and v>=0 and row["status"] in ("def","prov"),"invalid Swiss observation")
            key=(int(row["year"]),n,row["Update"])
            observations.append((key,str(v),row["status"]))
        need(len(observations)==len({tuple(x[0]) for x in observations}),"duplicate periods")
        warnings=["Partner-only Swiss trade, not national Russian trade","Currency and statistical coverage require source methodology review"]
    else:
        for row in rows:
            v=decimal.Decimal(str(row["primaryValue"]))
            need(v.is_finite() and v>=0 and row["partnerCode"]==643 and row["cmdCode"]=="TOTAL","Comtrade scope")
            observations.append(((str(row["reporterCode"]),str(row["period"]),row["flowCode"]),str(v),str(row["isReported"])))
        warnings=["Aggregate partner data; primary provenance and valuation require review"]
    need(bool(observations),"empty review")
    result={"job":t,"status":"reviewed_candidate","records":len(observations),"observation_sha256":sha(enc(observations).encode()),"warnings":warnings,"core_admissions":0}
    out.mkdir(parents=True,exist_ok=True);write(out/(t["id"]+".json"),result)
    print(enc(result))
if __name__=="__main__":
    assert capacity(None,10)==0 and capacity(1000,10)==0 and capacity(1100,10)==10 and capacity(30000,10)==30
    if sys.argv[1]=="plan":print(enc(plan()))
    elif sys.argv[1]=="work":work(json.loads(os.environ["REVIEW_JOB"]),pathlib.Path(sys.argv[2]))
    else:raise ValueError("unknown mode")
