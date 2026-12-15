"""Offline cross-provider archive planner; no paid calls, no automatic admission."""
import csv,hashlib,json,pathlib,re,sys,decimal
ROOT=pathlib.Path("data/external_workers/circleci/runs")
def canonical(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"))
def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok,msg):
    if not ok:raise ValueError(msg)
def main(out):
    out.mkdir(parents=True,exist_ok=False)
    jobs={}; rows={}; conflicts=[]; blocked=[]; files={}
    for p in sorted(ROOT.glob("*/summary.json")):
        raw=p.read_bytes();s=json.loads(raw);receipt=json.loads((p.parent/"receipt.json").read_text())
        need(s["provider"]=="circleci" and s["source_sha"]==receipt["source_sha"] and receipt["pipeline_id"]==p.parent.name and s["core_admissions"]==0,"invalid archive")
        files[str(p)]=sha(raw)
        for x in s["results"]:
            r=x["result"];task=x["task"];need(r["task"]==task and r["core_admissions"]==0,"scope")
            key=sha(canonical({"task":task,"source":r.get("source",{}).get("sha256"),"rows":r["rows"]}).encode())
            jobs.setdefault(key,{"task":task,"platform":"github","action":"offline_review","input_sha256":key,"rows":len(r["rows"]),"archive":str(p),"status":r["status"]})
            if r["status"]!="parsed":blocked.append({"task":task,"status":r["status"],"http_status":r.get("http_status"),"policy":"no automatic retry; review source and request scope"})
            for event in r.get("events",[]):
                if event.get("http_status") in (401,403,429):blocked.append({"task":task,"http_status":event["http_status"],"policy":"respect provider rate limits; no cross-platform retry"})
            if task not in ("swiss_import","swiss_export"):continue
            src=r["source"];need(re.fullmatch(r"[a-f0-9]{64}",src["sha256"]),"source hash")
            for row in r["rows"]:
                year=int(row["year"]);n=int(row["period"])
                need(row["country"]=="184" and row["Country_txt"]=="Russia" and row["Traffic_direction"]==("I" if task=="swiss_import" else "E"),"country/flow")
                need(1995<=year<=2026 and (1<=n<=12 or 24<=n<=27),"period")
                period=f"{year}-{n:02d}" if n<=12 else f"{year}-Q{n-23}"
                value=decimal.Decimal(row["Nominal_Value"])
                need(value.is_finite() and value>=0 and row["status"] in ("def","prov"),"value/status")
                rec={"metric":task,"period":period,"frequency":"M" if n<=12 else "Q","value":str(value),"unit":"CHF_candidate","source_url":src["url"],"source_sha256":src["sha256"],"publication_update":row["Update"],"publisher_status":row["status"],"scope":"Swiss partner trade, business-cycle total excludes specified valuables; not Russia national trade","review_status":"candidate_only"}
                ident=(task,period,row["Update"])
                if ident in rows and rows[ident]!=rec:conflicts.append(ident)
                else:rows[ident]=rec
    need(not conflicts,"conflicting same-vintage observations")
    ordered=sorted(rows.values(),key=lambda x:(x["metric"],x["period"],x["publication_update"]))
    if ordered:
        with (out/"swiss_candidates.csv").open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=list(ordered[0]));w.writeheader();w.writerows(ordered)
    plan={"input_sha256":sha(canonical({"files":files,"script":sha(pathlib.Path(__file__).read_bytes())}).encode()),"archive_files":len(files),"unique_review_tasks":len(jobs),"swiss_rows":len(ordered),"monthly_rows":sum(x["frequency"]=="M" for x in ordered),"quarterly_rows":sum(x["frequency"]=="Q" for x in ordered),"tasks":list(jobs.values()),"blocked":blocked,"external_calls":0,"core_admissions":0,"budget_policy":{"automatic_external_dispatch":False,"reason":"actual remaining credits must be verified before recurring work","max_parallel_ceiling":30,"reuse_archives_first":True}}
    (out/"plan.json").write_text(json.dumps(plan,ensure_ascii=False,indent=2)+"\n")
    print(canonical({k:v for k,v in plan.items() if k!="tasks"}))
if __name__=="__main__":main(pathlib.Path(sys.argv[1]))
