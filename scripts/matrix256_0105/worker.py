"""Full matrix: new EU member mirror histories and independent gap audits.
No paid API, no core admissions, one bounded request per reporting country.
"""
import csv, datetime as dt, gzip, hashlib, json, math, os, pathlib, re, sys, urllib.request, urllib.error, urllib.parse
from collections import defaultdict

COUNTRIES="AT BE BG HR CY CZ DK EE EL ES FI FR DE HU IE IT LV LT LU MT NL PL PT RO SK SI SE".split()
PRODUCTS="TOTAL 2709 2710 31 10 84 85 87".split()
INDICATORS=["VALUE_IN_EUROS","QUANTITY_IN_100KG"]
CORE=pathlib.Path("reports/block0051/table1.csv")
MONTH=re.compile(r"^(19[0-9]{2}|20[0-9]{2})-(0[1-9]|1[0-2])$")
COLS=["reporter","partner","product","flow","indicator","period","value","unit","source_sha256","status"]
def need(ok,msg):
    if not ok: raise ValueError(msg)
def dump(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def readcsv(path):
    with path.open(newline="",encoding="utf-8-sig") as f:
        reader=csv.DictReader(f);return reader.fieldnames,list(reader)
def writecsv(path,headers,rows):
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(headers);w.writerows(rows)
def core():
    h,rows=readcsv(CORE);need(len(rows)==38 and len({x["code"] for x in rows})==38,"core definitions")
    need(sum(int(x["expected"]) for x in rows)==6230,"core denominator changed")
    return h[10:],rows
def plan():
    _,rows=core()
    jobs=[{"id":"trade_"+c+"_"+p,"kind":"trade","country":c,"product":p,"code":""} for c in COUNTRIES for p in PRODUCTS]
    jobs += [{"id":"gap_"+x["code"],"kind":"gap","country":"","product":"","code":x["code"]} for x in rows]
    jobs += [{"id":"audit_energy","kind":"audit","country":"","product":"","code":"energy"},{"id":"audit_japan","kind":"audit","country":"","product":"","code":"japan"}]
    need(len(jobs)==256 and len({x["id"] for x in jobs})==256,"matrix count")
    print(json.dumps({"include":jobs},separators=(",",":")))
def fetch(country):
    need(country in COUNTRIES,"country")
    out=pathlib.Path("country-output");out.mkdir(exist_ok=False)
    q=[("lang","EN"),("freq","M"),("reporter",country),("partner","RU"),*[("product",x) for x in PRODUCTS],("flow","1"),("flow","2"),*[("indicators",x) for x in INDICATORS],("sinceTimePeriod","1992-01"),("untilTimePeriod","2026-11")]
    url="https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/DS-045409?"+urllib.parse.urlencode(q)
    m={"reporter":country,"source_url":url,"retrieved_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"status":"blocked","request_count":1}
    exit_code=0
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"application/json"})
        with urllib.request.urlopen(req,timeout=75) as r:
            need(urllib.parse.urlsplit(r.url).hostname=="ec.europa.eu" and urllib.parse.urlsplit(r.url).scheme=="https","unexpected final host")
            raw=r.read(8_000_001);need(0<len(raw)<=8_000_000,"size cap")
        obj=json.loads(raw)
        need(isinstance(obj,dict) and "value" in obj and "dimension" in obj,"not synchronous JSON-stat data")
        rows=decode(obj,country)
        need(len(rows)>0,"no observations")
        (out/"raw.json").write_bytes(raw)
        m.update(status="parsed",raw_sha256=hashlib.sha256(raw).hexdigest(),raw_bytes=len(raw),observations=len(rows),revision_hint=str(obj.get("updated",""))[:100])
    except urllib.error.HTTPError as e:
        m["reason"]="HTTP_"+str(e.code)
        if e.code==429:exit_code=2
    except (OSError,ValueError,KeyError,TypeError,IndexError) as e:
        m["reason"]=type(e).__name__+":"+str(e)[:200]
    dump(out/"manifest.json",m)
    print("Country",country,m["status"],m.get("observations",0),m.get("reason",""))
    if exit_code:sys.exit(exit_code)
def decode(obj,country):
    ids=obj["id"]; sizes=obj["size"]; vals=obj["value"]
    need(len(ids)==len(sizes)==7 and set(ids)=={"freq","reporter","partner","product","flow","indicators","time"},"dimensions")
    levels=[]
    for d,n in zip(ids,sizes):
        idx=obj["dimension"][d]["category"]["index"]
        a=sorted(idx,key=idx.get) if isinstance(idx,dict) else idx
        need(len(a)==n and n>0,"dimension size")
        levels.append(a)
    rows=[]; seen=set()
    for pos,val in (vals.items() if isinstance(vals,dict) else enumerate(vals)):
        if val is None:continue
        need(isinstance(val,(int,float)) and not isinstance(val,bool) and math.isfinite(val) and val>=0,"invalid value")
        k=int(pos);need(k>=0,"negative index"); p={}
        for d,n,a in reversed(list(zip(ids,sizes,levels))):
            p[d]=a[k%n];k//=n
        need(k==0 and p["freq"]=="M" and p["reporter"]==country and p["partner"]=="RU" and p["product"] in PRODUCTS and p["flow"] in ("1","2") and p["indicators"] in INDICATORS,"out of scope")
        period=p["time"];need(MONTH.fullmatch(period) and "1992-01"<=period<="2026-11","period scope")
        if p["product"]=="TOTAL" and p["indicators"]!="VALUE_IN_EUROS":continue
        key=(p["product"],p["flow"],p["indicators"],period)
        need(key not in seen,"duplicate");seen.add(key);rows.append((*key,val))
    return sorted(rows)
def normalize(rows,country,product,digest):
    monthly=[]; panel=[]; groups=defaultdict(dict)
    for prod,flow,ind,p,val in rows:
        if prod!=product:continue
        unit="EUR" if ind=="VALUE_IN_EUROS" else "metric_tonnes"
        value=val if ind=="VALUE_IN_EUROS" else val/10
        row=[country,"RU",prod,flow,ind,p,value,unit,digest,"partner_reported_auxiliary"]
        monthly.append(row)
        y,m=map(int,p.split("-"))
        if y>=2022:panel.append(row)
        else:groups[(flow,ind,y,(m-1)//3+1,unit)][m]=value
    for (flow,ind,y,q,unit),v in sorted(groups.items()):
        if set(v)==set(range(3*q-2,3*q+1)):
            panel.append([country,"RU",product,flow,ind,f"{y}-Q{q}",math.fsum(v.values()),unit,digest,"partner_reported_auxiliary"])
    return monthly,sorted(panel)
def trade(out,country,product):
    need(country in COUNTRIES and product in PRODUCTS,"scope")
    root=pathlib.Path("country-input")
    if not (root/"manifest.json").is_file():return {"status":"blocked","reason":"country_artifact_missing","monthly_rows":0,"panel_rows":0}
    m=json.loads((root/"manifest.json").read_text());need(m["reporter"]==country,"reporter mismatch")
    if m["status"]!="parsed":return {"status":"blocked","reason":m.get("reason","source_blocked"),"monthly_rows":0,"panel_rows":0}
    raw=root/"raw.json";need(sha(raw)==m["raw_sha256"],"raw checksum")
    rows=decode(json.loads(raw.read_text()),country)
    a,b=normalize(rows,country,product,m["raw_sha256"])
    if not a:return {"status":"no_data","monthly_rows":0,"panel_rows":0,"source_sha256":m["raw_sha256"]}
    writecsv(out/"monthly.csv",COLS,a);writecsv(out/"panel.csv",COLS,b)
    return {"status":"parsed","monthly_rows":len(a),"panel_rows":len(b),"source_sha256":m["raw_sha256"],"source_url":m["source_url"],"retrieved_utc":m["retrieved_utc"],"first_period":min(x[5] for x in a),"last_period":max(x[5] for x in a),"scope":"EU member's mirror trade; direction 1 imports from RF, 2 exports to RF; not Russian national total"}
def eligible(period,freq):
    if freq=="M":return True
    if freq=="Q":return "-Q" in period or period[-2:] in ("03","06","09","12")
    if freq=="Y":return period.endswith("-Q4") or period.endswith("-12")
    raise ValueError("unknown frequency")
def gap(out,code):
    periods,rows=core();x=next(r for r in rows if r["code"]==code);grid=[p for p in periods if eligible(p,x["frequency"])]
    filled=[p for p in grid if x[p].strip()]
    gaps=[p for p in grid if not x[p].strip()]
    writecsv(out/"gaps.csv",["code","period","status"],[(code,p,"missing") for p in gaps])
    return {"status":"audited","code":code,"expected":int(x["expected"]),"filled":int(x["filled"]),"confirmed":int(x["confirmed"]),"enumerated":len(grid),"enumerated_filled":len(filled),"enumerated_gaps":len(gaps),"grid_matches":len(grid)==int(x["expected"]) and len(filled)==int(x["filled"])}
def audit(out,code):
    if code=="energy":
        path=pathlib.Path("data/firecrawl_economic/runs/49363609768-1/candidates.csv")
        meta=json.loads(path.with_name("summary.json").read_text())
        need(sha(path)==meta["candidate_sha256"],"energy checksum")
        _,rows=readcsv(path);key=[(r["provider"],r["period"],r["metric"]) for r in rows]
        need(len(key)==len(set(key)) and all(r["core_admitted"]=="false" for r in rows),"energy duplicates or admission")
    elif code=="japan":
        path=pathlib.Path("data/parallel_research_0103/japan_oct2026.csv")
        _,rows=readcsv(path);key=[(r["period"],r["reporter"],r["partner"],r["flow"],r["commodity"],r["measure"]) for r in rows]
        need(len(key)==len(set(key)) and all(r["core_admitted"]=="false" for r in rows),"Japan duplicates or admission")
    else:raise ValueError("audit")
    return {"status":"audited","source":str(path),"sha256":sha(path),"rows":len(rows),"limitations":"Integrity and duplicate check only; no independent methodology approval"}
def work(id,kind,country,product,code):
    need(re.fullmatch(r"[A-Za-z0-9_]+",id),"id")
    out=pathlib.Path("processed");out.mkdir(exist_ok=False)
    try:
        m=trade(out,country,product) if kind=="trade" else gap(out,code) if kind=="gap" else audit(out,code)
    except (ValueError,KeyError,TypeError,StopIteration,OSError,IndexError) as e:
        m={"status":"failed","reason":type(e).__name__+":"+str(e)[:200]}
    m.update(id=id,kind=kind,country=country,product=product,core_admissions=0,files={p.name:sha(p) for p in out.iterdir() if p.is_file()})
    dump(out/"manifest.json",m);print(id,m["status"],m.get("panel_rows",""))
def test():
    sample=[("31","1","VALUE_IN_EUROS","2021-01",1),("31","1","VALUE_IN_EUROS","2021-02",2),("31","1","VALUE_IN_EUROS","2021-03",3),("31","1","VALUE_IN_EUROS","2021-04",4),("31","2","QUANTITY_IN_100KG","2022-01",10)]
    a,b=normalize(sample,"DE","31","x")
    need(len(a)==5 and len(b)==2 and any(x[5]=="2021-Q1" and x[6]==6 for x in b) and any(x[5]=="2022-01" and x[6]==1 for x in b),"aggregation")
    need(len(COUNTRIES)==27 and len(PRODUCTS)==8,"scope")
    need(eligible("2000-Q4","Y") and not eligible("2022-02","Q"),"grid")
    print("offline tests passed")
def collect():
    run=os.environ["GITHUB_RUN_ID"];need(run.isdigit(),"run")
    out=pathlib.Path("data/matrix256_0105/runs")/(run+"-1");out.mkdir(parents=True,exist_ok=False)
    _,core_rows=core()
    planned={"trade_"+c+"_"+p for c in COUNTRIES for p in PRODUCTS}|{"gap_"+r["code"] for r in core_rows}|{"audit_energy","audit_japan"}
    tasks=[];seen=set();monthly_count=0;panel_count=0;keys=set();gap_rows=[]
    with gzip.open(out/"monthly.csv.gz","wt",encoding="utf-8",newline="") as ma,gzip.open(out/"panel.csv.gz","wt",encoding="utf-8",newline="") as pa:
        mw=csv.writer(ma);pw=csv.writer(pa);mw.writerow(COLS);pw.writerow(COLS)
        for folder in sorted(pathlib.Path("gathered").glob("processed-*")):
            m=json.loads((folder/"manifest.json").read_text());id=m["id"]
            need(id in planned and id not in seen and folder.name=="processed-"+id and m["core_admissions"]==0,"task identity");seen.add(id)
            for name,digest in m["files"].items():need(name in ("monthly.csv","panel.csv","gaps.csv") and sha(folder/name)==digest,"artifact integrity")
            if m["kind"]=="trade" and m["status"]=="parsed":
                for filename,writer,countkey in (("monthly.csv",mw,"monthly_rows"),("panel.csv",pw,"panel_rows")):
                    with (folder/filename).open(newline="",encoding="utf-8") as f:
                        reader=csv.reader(f);need(next(reader)==COLS,"schema");n=0
                        for row in reader:
                            need(len(row)==len(COLS) and row[0]==m["country"] and row[2]==m["product"] and row[1]=="RU" and row[8]==m["source_sha256"],"row scope")
                            key=(filename,*row[:6]);need(key not in keys,"duplicate integrated row");keys.add(key);writer.writerow(row);n+=1
                        need(n==m[countkey],"count")
                        if filename=="monthly.csv":monthly_count+=n
                        else:panel_count+=n
            if (folder/"gaps.csv").is_file():
                _,rr=readcsv(folder/"gaps.csv");gap_rows.extend([[x["code"],x["period"],x["status"]] for x in rr])
            tasks.append(m)
    writecsv(out/"gaps.csv",["code","period","status"],gap_rows)
    countries=[]
    for folder in sorted(pathlib.Path("raw-gathered").glob("country-*")):
        m=json.loads((folder/"manifest.json").read_text());need(m["reporter"] in COUNTRIES and folder.name=="country-"+m["reporter"],"country artifact")
        if m["status"]=="parsed":
            p=folder/"raw.json";need(sha(p)==m["raw_sha256"],"country hash")
            with gzip.open(out/("raw_"+m["reporter"]+".json.gz"),"wb") as gz:gz.write(p.read_bytes())
        countries.append(m)
    summary={"planned_matrix_jobs":256,"received_matrix_jobs":len(tasks),"missing_tasks":sorted(planned-seen),"countries_planned":27,"country_reports":len(countries),"countries_parsed":sum(x["status"]=="parsed" for x in countries),"network_requests_reported":sum(x["request_count"] for x in countries),"trade_jobs_parsed":sum(x["kind"]=="trade" and x["status"]=="parsed" for x in tasks),"gap_audits":sum(x["kind"]=="gap" and x["status"]=="audited" for x in tasks),"candidate_audits":sum(x["kind"]=="audit" and x["status"]=="audited" for x in tasks),"monthly_observations":monthly_count,"quarterly_monthly_panel_rows":panel_count,"core_admissions":0,"core_expected":sum(int(r["expected"]) for r in core_rows),"core_filled":sum(int(r["filled"]) for r in core_rows),"core_confirmed":sum(int(r["confirmed"]) for r in core_rows),"countries":countries,"tasks":tasks,"file_sha256":{p.name:sha(p) for p in out.iterdir() if p.is_file()},"limitations":"Member mirror trade; country and commodity totals overlap; never sum mixed levels. National RF series not inferred. Missing values remain absent. Raw snapshots are source-versioned."}
    dump(out/"summary.json",summary)
    print(json.dumps({k:v for k,v in summary.items() if k not in ("countries","tasks","file_sha256","missing_tasks")}))
if __name__=="__main__":
    cmd=sys.argv[1]
    if cmd=="plan":plan()
    elif cmd=="fetch":fetch(sys.argv[2])
    elif cmd=="work":work(*sys.argv[2:])
    elif cmd=="collect":collect()
    elif cmd=="test":test()
