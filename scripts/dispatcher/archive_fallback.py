"""Independent archived-data tasks; candidate outputs only, no automatic core approval."""
import csv,calendar,hashlib,json,pathlib,re
from collections import defaultdict
from datetime import date,timedelta
from decimal import Decimal
ROOT=pathlib.Path("data/dispatcher/productive_runs")
BASE=pathlib.Path("data/price_research/runs/49320166440-1")
TASKS=[
 {"id":"fuel_quote_coverage_v1","code":"PETROL_PRICE","path":str(BASE/"fuel_consolidated.csv"),"git_blob":"8ebe9b018754bed0a3baee30f4e8c3cf8a83dd86","kind":"fuel","potential":183},
 {"id":"retail_matched_category_weeks_v1","code":"CPI_YOY","path":str(BASE/"retail/retail_weekly_research.csv"),"sha256":"c4eeb424b122024573b9ef72df4ab6694d03e794b285718065fac5e223685f19","kind":"retail","potential":183},
]
def need(v,m):
    if not v:raise ValueError(m)
def sha(b):return hashlib.sha256(b).hexdigest()
def receipt(t):return ROOT/t["id"]/"result.json"
def select(tasks,exists):
    return next((t for t in tasks if not exists(t)),None)
def plan():
    t=select(TASKS,lambda t:receipt(t).exists())
    return {"ready":t is not None,"recipe":t["id"] if t else None,"kind":"archive_candidate","max_new_cells":0,"remaining":sum(not receipt(x).exists() for x in TASKS)}
def fuel(rows):
    by=defaultdict(dict)
    for r in rows:
        if r["grade"]!="АИ-95":continue
        a,b=date.fromisoformat(r["interval_start"]),date.fromisoformat(r["interval_end"])
        v=Decimal(r["rub_per_litre"])
        need(b>a and v.is_finite() and v>0 and r["source"].startswith("https://") and re.fullmatch(r"[a-f0-9]{64}",r["page_sha256"]),"fuel row")
        key=b.isoformat()
        need(key not in by[key[:7]] or by[key[:7]][key]==v,"conflicting quote")
        by[key[:7]][key]=v
    result=[]
    for month,quotes in sorted(by.items()):
        y,m=map(int,month.split("-"))
        mondays=[date(y,m,d).isoformat() for d in range(1,calendar.monthrange(y,m)[1]+1) if date(y,m,d).weekday()==0]
        result.append({"period":month,"observed_dates":sorted(quotes),"missing_mondays":sorted(set(mondays)-set(quotes)),"quote_count":len(quotes),"sample_mean_rub_l":str(sum(quotes.values())/len(quotes)),"core_admitted":False,"reason":"end-of-period quotes; not a verified weighted monthly station sample"})
    return result
def retail(rows):
    obs={}
    for r in rows:
        d=date.fromisoformat(r["week"]);v=Decimal(r["geometric_mean_posted_price"])
        k=(r["category"],d)
        need(k not in obs and int(r["valid_price_rows"])>0 and v.is_finite() and v>0,"retail row")
        obs[k]=v
    pairs=[]
    for (cat,d),v in sorted(obs.items()):
        past=d-timedelta(days=364)
        if (cat,past) in obs:
            pairs.append({"category":cat,"week":d.isoformat(),"comparison_week":past.isoformat(),"relative_percent":str((v/obs[cat,past]-1)*100),"core_admitted":False})
    return pairs
def run():
    t=select(TASKS,lambda t:receipt(t).exists())
    if not t:return
    out=receipt(t).parent;out.mkdir(parents=True,exist_ok=False)
    result={"recipe":t["id"],"code":t["code"],"core_admissions":0,"status":"blocked"}
    try:
        p=pathlib.Path(t["path"]);raw=p.read_bytes()
        need(sha(raw)==t["sha256"] if "sha256" in t else hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==t["git_blob"],"archive hash mismatch")
        rows=list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
        candidates=fuel(rows) if t["kind"]=="fuel" else retail(rows)
        cp=out/"candidates.json";cp.write_text(json.dumps(candidates,ensure_ascii=False,indent=2)+"\n")
        result.update(status="review_candidates",source=t["path"],source_sha256=sha(raw),candidate_sha256=sha(cp.read_bytes()),input_rows=len(rows),candidate_rows=len(candidates),reason="candidate evidence only; no verified national definition or full source provenance")
    except (OSError,ValueError,KeyError,ArithmeticError) as e:result["reason"]=str(e)[:500]
    receipt(t).write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n");print(json.dumps(result,ensure_ascii=False))
def selftest():
    need(select([1,2,3],lambda x:x==1)==2,"blocked first task must not block second")
    need(select([1,2],lambda x:True) is None,"no blind repetition")
    r=fuel([{"grade":"АИ-95","interval_start":"2026-11-02","interval_end":"2026-11-09","rub_per_litre":"75.69","source":"https://example.org","page_sha256":"a"*64}])
    need(r[0]["quote_count"]==1 and "2026-11-02" in r[0]["missing_mondays"] and not r[0]["core_admitted"],"fuel coverage")
    r=retail([{"category":"x","week":"2021-01-03","valid_price_rows":"1","geometric_mean_posted_price":"10"},{"category":"x","week":"2022-01-02","valid_price_rows":"1","geometric_mean_posted_price":"12"}])
    need(len(r)==1 and Decimal(r[0]["relative_percent"])==20 and not r[0]["core_admitted"],"paired category")
    print("archive fallback tests passed")
