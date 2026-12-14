"""Research panel integration, coverage and retrospective baselines; never admits core cells."""
import csv, hashlib, json, math, os, pathlib, re, statistics
ROOT=pathlib.Path(".")
BASE=ROOT/"reports/block0051/checkpoint0073/table1_auxiliary_expanded.csv"
def need(x,m):
    if not x: raise ValueError(m)
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    with p.open(newline="",encoding="utf-8") as f:
        r=csv.reader(f); return next(r),list(r)
def save(p,h,rows):
    with p.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(h);w.writerows(rows)
def number(v):
    x=float(v);need(math.isfinite(x),"nonfinite");return x
def main():
    folders=[p for p in (ROOT/"data/bulk_v4/runs").iterdir() if p.is_dir() and re.fullmatch(r"\d+-\d+",p.name) and (p/"summary.json").exists()]
    source=max(folders,key=lambda p:tuple(map(int,p.name.split("-"))))
    meta=json.loads((source/"summary.json").read_text())
    need(meta["successful_sources"]==10,"incomplete latest snapshot; retain prior reports")
    h,old=read(BASE);grid=h[10:];need(len(grid)==len(set(grid))==183,"time grid")
    codes=set();old_count=0
    for row in old:
        need(len(row)==len(h) and row[0] not in codes,"old panel structure")
        codes.add(row[0]);vals=[number(v) for v in row[10:] if v!=""]
        need(len(vals)==int(row[7]),"old filled count");old_count+=len(vals)
    path=source/"auxiliary_panel.csv"
    need(digest(path)==meta["panel_sha256"],"panel checksum")
    nh,rows=read(path)
    need(nh==["product","flow","indicator","period","unit","value","source","raw_sha256","retrieved","status"],"v4 schema")
    need(len(rows)==meta["auxiliary_cells"],"v4 count")
    series={}; lineage=[];outside=0;seen=set()
    for prod,flow,ind,period,unit,val,name,sha,retrieved,status in rows:
        need(flow in ("1","2") and ind in ("VALUE_IN_EUROS","QUANTITY_IN_100KG"),"scope")
        need(status=="auxiliary_partner_customs_EU_valuation" and re.fullmatch(r"[0-9a-f]{64}",sha),"origin")
        manifest=json.loads((source/name/"manifest.json").read_text())
        need(manifest["sha256"]==sha and manifest["retrieved"]==retrieved,"lineage")
        period=re.sub(r"^(\d{4})Q([1-4])$",r"\1-Q\2",period)
        code=f"EU_V4_{prod}_{flow}_{'EUR' if ind=='VALUE_IN_EUROS' else 'T'}"
        key=(code,period);need(key not in seen,"duplicate");seen.add(key)
        val=number(val);need(val>=0,"negative trade")
        if period not in grid: outside+=1;continue
        record=series.setdefault(code,{"name":name,"unit":unit,"flow":flow,"vals":{}})
        record["vals"][period]=val
        lineage.append((code,period,val,name,sha,retrieved,status))
    combined=list(old)
    for code,s in sorted(series.items()):
        need(code not in codes,"code collision")
        v=s["vals"];n=len(v)
        combined.append([code,s["name"]+" / "+("RF to EU" if s["flow"]=="1" else "EU to RF"),"EU27",s["unit"],"M","auxiliary_partner_customs_EU_valuation",len(grid),n,100*n/len(grid),0,*[v.get(p,"") for p in grid]])
    new_count=sum(len(s["vals"]) for s in series.values())
    need(new_count+outside==len(rows),"accounting")
    run=os.environ["GITHUB_RUN_ID"]; attempt=os.environ["GITHUB_RUN_ATTEMPT"]
    need(run.isdigit() and attempt.isdigit(),"run")
    out=ROOT/"data/automation/runs"/f"{run}-{attempt}";out.mkdir(parents=True,exist_ok=False)
    save(out/"auxiliary_panel.csv",h,combined)
    save(out/"lineage_v4.csv",["code","period","value","source","raw_sha256","retrieved","status"],lineage)
    save(out/"coverage.csv",["code","filled","expected","missing","status"],[(r[0],r[7],r[6],int(r[6])-int(r[7]),r[5]) for r in combined])
    monthly=[p for p in grid if re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])",p)]
    errors=[]
    for row in combined:
        values=dict(zip(grid,row[10:]))
        vals=[number(values[p]) if values[p]!="" else None for p in monthly]
        for horizon in (3,6):
            for method in ("last","mean3","seasonal12"):
                pairs=[]
                for origin in range(11,len(vals)-horizon):
                    target=origin+horizon; actual=vals[target]
                    train=vals[origin-11:origin+1]
                    if actual is None or any(v is None for v in train):continue
                    forecast=train[-1] if method=="last" else statistics.mean(train[-3:]) if method=="mean3" else vals[target-12]
                    pairs.append((actual,forecast))
                if len(pairs)<12:continue
                abs_err=sum(abs(a-b) for a,b in pairs); denom=sum(abs(a) for a,b in pairs)
                errors.append((row[0],horizon,method,len(pairs),abs_err/len(pairs),100*abs_err/denom if denom else "","retrospective latest-vintage only; not production forecast"))
    save(out/"baseline_errors.csv",["code","months","method","test_count","mae","wape_pct","limitation"],errors)
    summary={"input_snapshot":source.name,"base_sha256":digest(BASE),"v4_sha256":digest(path),"base_series":len(old),"base_cells":old_count,"new_series":len(series),"new_cells":new_count,"outside_grid":outside,"combined_series":len(combined),"combined_cells":old_count+new_count,"baseline_comparisons":len(errors),"new_core_admissions":0,"panel_sha256":digest(out/"auxiliary_panel.csv"),"limitations":"Research auxiliaries; distinct series not additive, latest vintage backtest not real-time; no admission to core."}
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__":main()
