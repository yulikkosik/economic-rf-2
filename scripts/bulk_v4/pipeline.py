"""Additional EU partner-customs history. No automatic admission to core."""
import csv, hashlib, json, math, os, pathlib, shutil, sys
from collections import defaultdict
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"bulk_v3"))
import worker
PRODUCTS={"fertilizer":"31","cereals":"10","iron_steel":"72","articles_steel":"73","aluminium":"76","electrical":"85","vehicles":"87","pharmaceuticals":"30","plastics":"39","wood":"44"}
worker.PRODUCTS=PRODUCTS
worker.YEARS={}
def require(condition,message):
    if not condition: raise ValueError(message)
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def aggregate(rows):
    months={}
    for p,product,flow,indicator,value in rows:
        key=(product,flow,indicator,p)
        value=float(value)
        require(key not in months and math.isfinite(value) and value>=0,"invalid or duplicate month")
        months[key]=value
    groups=defaultdict(dict)
    result=[]
    for (product,flow,indicator,p),value in sorted(months.items()):
        year,month=map(int,p.split("-"))
        unit="million EUR" if indicator=="VALUE_IN_EUROS" else "tonnes"
        scaled=value/(1e6 if indicator=="VALUE_IN_EUROS" else 10)
        if year>=2022:
            result.append((product,flow,indicator,p,unit,scaled))
        else:
            groups[(product,flow,indicator,year,(month-1)//3+1,unit)][month]=scaled
    for (product,flow,indicator,year,q,unit),values in groups.items():
        if set(values)==set(range(3*q-2,3*q+1)):
            result.append((product,flow,indicator,f"{year}Q{q}",unit,math.fsum(values.values())))
    return sorted(result)
def collect():
    run=os.environ["GITHUB_RUN_ID"]; attempt=os.environ["GITHUB_RUN_ATTEMPT"]
    require(run.isdigit() and attempt.isdigit(),"invalid run")
    out=pathlib.Path("data/bulk_v4/runs")/f"{run}-{attempt}"
    out.mkdir(parents=True,exist_ok=False)
    all_rows=[]; statuses=[]
    for name,product in PRODUCTS.items():
        folder=pathlib.Path("collected")/("v4-"+name)
        dest=out/name; dest.mkdir()
        try:
            m=json.loads((folder/"manifest.json").read_text())
            require(m["source"]==name and m["status"]=="parsed","source did not parse")
            raw=folder/"raw.json"; data=folder/"data.csv"
            require(sha(raw)==m["sha256"],"raw checksum")
            expected=worker.decode(json.loads(raw.read_text()),product,["VALUE_IN_EUROS","QUANTITY_IN_100KG"])
            with data.open(newline="",encoding="utf-8") as f:
                reader=csv.reader(f); require(next(reader)==["period","product","flow","indicator","value"],"header")
                rows=list(reader)
            require(len(rows)==len(expected)==m["rows"],"row count")
            require(all(a[:4]==b[:4] and float(a[4])==float(b[4]) for a,b in zip(rows,expected)),"raw mismatch")
            series=aggregate(rows)
            for filename in ("manifest.json","raw.json","data.csv","dimensions.json"):
                shutil.copyfile(folder/filename,dest/filename)
            all_rows.extend([(*r,name,m["sha256"],m["retrieved"],"auxiliary_partner_customs_EU_valuation") for r in series])
            statuses.append({"source":name,"status":"verified_extract","raw_rows":len(rows),"panel_cells":len(series)})
        except Exception as e:
            statuses.append({"source":name,"status":"failed","error":str(e)})
            if (folder/"manifest.json").exists(): shutil.copyfile(folder/"manifest.json",dest/"manifest.json")
    keys=[r[:4] for r in all_rows]
    require(len(set(keys))==len(keys),"duplicate integrated cells")
    with (out/"auxiliary_panel.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(["product","flow","indicator","period","unit","value","source","raw_sha256","retrieved","status"]);w.writerows(sorted(all_rows))
    summary={"run":run,"attempt":attempt,"sources":statuses,"successful_sources":sum(s["status"]=="verified_extract" for s in statuses),"raw_rows":sum(s.get("raw_rows",0) for s in statuses),"auxiliary_cells":len(all_rows),"new_core_admissions":0,"panel_sha256":sha(out/"auxiliary_panel.csv"),"limitations":"EU-side valuation, source revisions, overlapping product aggregates; not national totals or independently confirmed core indicators"}
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(summary,ensure_ascii=False))
def selftest():
    rows=[["2021-01","31","1","VALUE_IN_EUROS","1000000"],["2021-02","31","1","VALUE_IN_EUROS","2000000"],["2021-03","31","1","VALUE_IN_EUROS","3000000"],["2021-04","31","1","VALUE_IN_EUROS","8000000"],["2022-01","31","1","QUANTITY_IN_100KG","50"]]
    require(aggregate(rows)==[("31","1","QUANTITY_IN_100KG","2022-01","tonnes",5.0),("31","1","VALUE_IN_EUROS","2021Q1","million EUR",6.0)],"aggregation regression")
    for bad in (rows+[rows[0]], [["2022-01","31","1","VALUE_IN_EUROS","nan"]], [["2022-01","31","1","VALUE_IN_EUROS","-1"]]):
        try: aggregate(bad)
        except ValueError: continue
        raise AssertionError("invalid data accepted")
    print("4 regression cases passed")
if __name__=="__main__":
    if sys.argv[1]=="collect": collect()
    elif sys.argv[1]=="test": selftest()
    else: worker.main()
