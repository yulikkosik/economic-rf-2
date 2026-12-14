"""Gap-driven research dispatcher; no automatic admission to the core."""
import csv, hashlib, io, json, math, os, pathlib, re, statistics, sys, urllib.request, urllib.parse, zipfile
from collections import defaultdict
from datetime import datetime, timezone
CORE=pathlib.Path("reports/block0051/table1.csv")
AUX=pathlib.Path("data/automation/runs/49288976873-1/auxiliary_panel.csv")
CENSUS=pathlib.Path("data/bulk_ingest/runs/49280563583-1/census/data.csv")
SOURCES={
"usda":("https://apps.fas.usda.gov/psdonline/downloads/psd_alldata_csv.zip",["GRAIN","CROP_AREA"],"usda_zip"),
"prices":("https://data.mendeley.com/datasets/n3zjsfdbvr/2",["CPI_YOY","FOOD_COST","RETAIL_REAL","BUY_POWER"],"catalog"),
"prices_old":("https://data.mendeley.com/datasets/wt93jy5f2x/1",["CPI_YOY","RETAIL_REAL"],"catalog"),
"kontur":("https://kontur.ru/press/news/82966-dinamika_registracii_likvidacii_i_bankrotstv",["CORP_FAILURES"],"catalog"),
"novatek":("https://www.novatek.ru/common/upload/doc/Novatek_FS_12m2025_ENG.pdf",["CORP_DEBT","GAS_OUTPUT"],"catalog"),
"bis":("https://data.bis.org/",["BANK_LOANS","NPL_90","BANK_LCR","CORP_DEBT"],"catalog"),
"levada":("https://www.levada.ru/indikatory/sotsialno-ekonomicheskie-indikatory/",["REAL_INCOME","EMP_RATE","BUY_POWER"],"catalog"),
"portwatch":("https://portwatch.imf.org/",["EXPORT","IMPORT","IND_OUTPUT"],"catalog"),
"jodi":("https://www.jodidata.org/",["OIL_OUTPUT","GAS_OUTPUT","REFINING"],"catalog"),
"crea":("https://energyandcleanair.org/",["OIL_OUTPUT","EXPORT","FED_REVENUE"],"catalog"),
"bofit":("https://www.bofit.fi/en/",["GDP_REAL","FED_SPEND","FED_REVENUE","M2_RUB"],"catalog"),
"cropwatch":("https://www.cropwatch.com.cn/",["GRAIN","CROP_AREA"],"catalog")}
def need(ok,message):
    if not ok: raise ValueError(message)
def read(path):
    with path.open(newline="",encoding="utf-8-sig") as f:
        r=csv.DictReader(f); return r.fieldnames,list(r)
def write(path,header,rows):
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(header);w.writerows(rows)
def sha(b):return hashlib.sha256(b).hexdigest()
def finite(v):
    x=float(v);need(math.isfinite(x),"nonfinite");return x
def dump(path,x):path.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n")
def core():
    h,r=read(CORE);need(len(r)==38 and len({x["code"] for x in r})==38,"38 definitions")
    need(sum(int(x["expected"]) for x in r)==6230,"core denominator")
    for x in r:
        need(sum(bool(x[p]) for p in h[10:])==int(x["filled"]),"core coverage")
    return h[10:],r
def plan():
    _,rows=core()
    tasks=[]
    for name,(_,codes,kind) in SOURCES.items():
        gap=sum(int(x["expected"])-int(x["filled"]) for x in rows if x["code"] in codes)
        if gap:tasks.append({"id":"source_"+name,"priority":gap})
    for x in rows:
        tasks.append({"id":"audit_"+x["code"],"priority":int(x["expected"])-int(x["filled"])})
    tasks += [{"id":"trade_candidates","priority":366},{"id":"aux_diagnostics","priority":200},{"id":"registry_audit","priority":100}]
    tasks.sort(key=lambda x:(-x["priority"],x["id"]))
    need(len(tasks)<=256,"matrix limit")
    print(json.dumps({"include":tasks},separators=(",",":")))
def fetch(url,cap):
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"*/*"})
    with urllib.request.urlopen(req,timeout=35) as r:
        need(urllib.parse.urlsplit(r.url).scheme=="https","non-https redirect")
        data=r.read(cap+1);need(0<len(data)<=cap,"response size cap")
        return data,{"url":url,"final_host":urllib.parse.urlsplit(r.url).hostname,"bytes":len(data),"sha256":sha(data),"content_type":r.headers.get("Content-Type"),"etag":r.headers.get("ETag"),"last_modified":r.headers.get("Last-Modified"),"retrieved":datetime.now(timezone.utc).isoformat()}
def source(name,out):
    url,codes,kind=SOURCES[name]
    b,m=fetch(url,35_000_000 if kind=="usda_zip" else 15_000_000)
    m.update({"targets":codes,"status":"catalog_retrieved","core_admissions":0,"scope":"candidate source; primary provenance and definitions require audit"})
    if kind=="usda_zip":
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            files=[i for i in z.infolist() if i.filename.lower().endswith(".csv") and not i.is_dir()]
            need(len(files)==1 and files[0].file_size<=400_000_000,"unexpected archive")
            with z.open(files[0]) as f:
                reader=csv.DictReader(io.TextIOWrapper(f,encoding="utf-8-sig",errors="strict"))
                headers=reader.fieldnames
                need(headers and "Country_Name" in headers and "Market_Year" in headers,"PSD schema")
                selected=[]
                for row in reader:
                    if row["Country_Name"].strip().lower() in ("russia","russian federation") and int(row["Market_Year"])>=1991:
                        selected.append([row[k] for k in headers])
                need(selected,"no Russia subset")
                write(out/"usda_russia.csv",headers,selected)
                m.update(status="research_extract",rows=len(selected),columns=headers,scope="USDA marketing-year commodity estimates; not automatically calendar-year or independently measured")
    else:
        # Keep metadata and a checksum, not a copyrighted document in the public repository.
        m["rows"]=0
        if "html" in (m["content_type"] or "").lower():
            t=b.decode("utf-8",errors="replace")
            title=re.search(r"<title[^>]*>(.*?)</title>",t,re.I|re.S)
            m["title"]=re.sub(r"\s+"," ",title.group(1)).strip()[:250] if title else None
    return m
def audit(code,out):
    grid,rows=core(); x=next(r for r in rows if r["code"]==code)
    gaps=[p for p in grid if not x[p] and (x["frequency"]=="M" or x["frequency"]=="Q" and ("-Q" in p or p[-2:] in ("03","06","09","12")) or x["frequency"]=="Y" and ("-Q4" in p or p.endswith("-12")))]
    # The declared denominator is authoritative; discrepancies are surfaced, not hidden.
    linked=[n for n,(_,codes,_) in SOURCES.items() if code in codes]
    write(out/"gaps.csv",["code","period","status"],[(code,p,"missing") for p in gaps])
    return {"status":"audited","code":code,"expected":int(x["expected"]),"filled":int(x["filled"]),"confirmed":int(x["confirmed"]),"missing":int(x["expected"])-int(x["filled"]),"enumerated_gaps":len(gaps),"grid_rule_matches":len(gaps)==int(x["expected"])-int(x["filled"]),"candidate_sources":linked}
def trade(out):
    grid,_=core();h,rows=read(CENSUS)
    need(h==["period","us_exports_to_ru_million_usd","us_imports_from_ru_million_usd"],"Census schema")
    values={r["period"]:(finite(r[h[1]]),finite(r[h[2]])) for r in rows}
    need(len(values)==len(rows),"Census duplicates")
    result=[]
    for p in grid:
        if "-Q" in p:
            y,q=p.split("-Q");q=int(q);months=[f"{y}-{m:02d}" for m in range(3*q-2,3*q+1)]
        else:months=[p]
        if not all(m in values for m in months):continue
        for code,k in (("EXPORT",1),("IMPORT",0)):
            result.append((code,"USA",p,"thousand USD",round(math.fsum(values[m][k] for m in months)*1000,6),"US Census partner valuation; US imports/exports not RF FOB/CIF national total","candidate_review"))
    write(out/"core_trade_candidates.csv",["code","partner","period","unit","value","valuation","status"],result)
    return {"status":"candidate_extract","rows":len(result),"source_sha256":sha(CENSUS.read_bytes()),"core_admissions":0}
def diagnostics(out):
    h,rows=read(AUX); periods=[p for p in h[10:] if re.fullmatch(r"\d{4}-\d{2}",p)]
    signals=[]; coverage=[]
    for x in rows:
        vals=[finite(x[p]) if x[p] else None for p in periods]
        coverage.append((x["code"],sum(v is not None for v in vals),len(vals)))
        for i in range(24,len(vals)):
            a=vals[i-24:i];v=vals[i]
            if v is None or any(t is None for t in a):continue
            med=statistics.median(a);mad=statistics.median(abs(t-med) for t in a)
            if mad:
                z=(v-med)/(1.4826*mad)
                signals.append((x["code"],periods[i],v,med,z,int(abs(z)>=3)))
    write(out/"structural_diagnostics.csv",["code","period","value","past_median","robust_z","flag"],signals)
    write(out/"monthly_coverage.csv",["code","filled","expected"],coverage)
    return {"status":"computed","rows":len(signals),"signals":sum(r[-1] for r in signals),"series":len(rows),"limitations":"latest-vintage trailing diagnostics; not causal or calibrated crisis probabilities"}
def registry(out):
    h,rows=read(pathlib.Path("data/data_sources_registry.csv"))
    need(len(rows)==59,"registry count changed; review")
    write(out/"source_inventory.csv",h,[[r[k] for k in h] for r in rows])
    return {"status":"inventoried","rows":len(rows),"limitations":"inventory not source approval"}
def work(task):
    need(re.fullmatch(r"[A-Za-z0-9_]+",task),"invalid task")
    out=pathlib.Path("dispatch-output")/task;out.mkdir(parents=True,exist_ok=True)
    try:
        if task.startswith("source_"): result=source(task[7:],out)
        elif task.startswith("audit_"):result=audit(task[6:],out)
        elif task=="trade_candidates":result=trade(out)
        elif task=="aux_diagnostics":result=diagnostics(out)
        elif task=="registry_audit":result=registry(out)
        else:raise ValueError("unknown task")
    except Exception as e:result={"status":"failed","error":repr(e)}
    result["task"]=task;result["files"]={p.name:sha(p.read_bytes()) for p in out.iterdir() if p.is_file()}
    dump(out/"manifest.json",result);print(json.dumps(result,ensure_ascii=False))
    if result["status"]=="failed":sys.exit(1)
def collect():
    import shutil
    grid,rows=core();run=os.environ["GITHUB_RUN_ID"];attempt=os.environ["GITHUB_RUN_ATTEMPT"]
    need(run.isdigit() and attempt.isdigit(),"run")
    out=pathlib.Path("data/dispatcher/runs")/f"{run}-{attempt}";out.mkdir(parents=True)
    tasks=[]
    for folder in sorted(pathlib.Path("collected").glob("dispatch-*")):
        m=json.loads((folder/"manifest.json").read_text());need(folder.name=="dispatch-"+m["task"],"task mismatch")
        for name,digest in m["files"].items():
            need(pathlib.Path(name).name==name and sha((folder/name).read_bytes())==digest,"artifact integrity")
        shutil.copytree(folder,out/m["task"]);tasks.append(m)
    audits=[m for m in tasks if m["status"]=="audited"]
    need(len(audits)==38 and sum(m["expected"] for m in audits)==6230,"incomplete core audit")
    write(out/"gap_priority.csv",["code","expected","filled","confirmed","missing","enumerated_gaps","grid_rule_matches","candidate_sources"],[(m["code"],m["expected"],m["filled"],m["confirmed"],m["missing"],m["enumerated_gaps"],m["grid_rule_matches"],";".join(m["candidate_sources"])) for m in sorted(audits,key=lambda m:-m["missing"])])
    summary={"planned_tasks":len(SOURCES)+38+3,"received_tasks":len(tasks),"successful_tasks":sum(m["status"]!="failed" for m in tasks),"failed_tasks":[m for m in tasks if m["status"]=="failed"],"core_expected":sum(m["expected"] for m in audits),"core_filled":sum(m["filled"] for m in audits),"core_confirmed":sum(m["confirmed"] for m in audits),"core_admissions":0,"grid_rule_mismatches":[m["code"] for m in audits if not m["grid_rule_matches"]],"tasks":tasks}
    dump(out/"summary.json",summary);print(json.dumps({k:v for k,v in summary.items() if k!="tasks"},ensure_ascii=False))
if __name__=="__main__":
    if sys.argv[1]=="plan":plan()
    elif sys.argv[1]=="collect":collect()
    else:work(sys.argv[1])
