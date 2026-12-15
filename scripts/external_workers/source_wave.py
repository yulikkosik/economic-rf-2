"""Bounded independent partner-trade collection, candidates only."""
import csv
import io
import datetime as dt
import hashlib
import itertools
import json
import math
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
import comtrade_preview as ct
TASKS=("swiss_import","swiss_export")
def need(ok,msg):
    if not ok: raise ValueError(msg)
def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def rev():
    return subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
def fetch(url,cap=3_000_000):
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=20) as r:
        raw=r.read(cap+1)
        need(0<len(raw)<=cap and urllib.parse.urlsplit(r.url).scheme=="https","response size or protocol")
        return json.loads(raw),{"url":url,"retrieved_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
def eurostat():
    url="https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/ei_eteu27_2020_m?lang=EN&partner=RU&sinceTimePeriod=2022-01"
    p,m=fetch(url)
    ids=p["id"];sizes=p["size"];dims=p["dimension"]
    need("partner" in ids and "time" in ids and len(ids)==len(sizes),"dataset dimensions")
    labels={}
    for key,n in zip(ids,sizes):
        idx=dims[key]["category"]["index"]
        codes=idx if isinstance(idx,list) else sorted(idx,key=idx.get)
        need(len(codes)==n,"dimension length")
        labels[key]=codes
    need(labels["partner"]==["RU"],"partner mismatch")
    need(math.prod(sizes)<=100000,"cell cap")
    values=p["value"];flags=p.get("status",{})
    need(isinstance(values,dict),"sparse values required")
    rows=[]
    for i,combo in enumerate(itertools.product(*(labels[k] for k in ids))):
        v=values.get(str(i))
        if v is None:continue
        need(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v),"numeric")
        row=dict(zip(ids,combo));row.update(value=v,status=flags.get(str(i)))
        rows.append(row)
    need(rows,"no observations; not zero")
    return {"status":"parsed","source":m,"dimensions":{k:dims[k]["category"].get("label",{}) for k in ids},"rows":rows,
            "scope":"EU reporter trade with Russia; preserve every unit and adjustment; not Russian national exports/imports."}
def comtrade():
    rows=[];events=[]
    # One worker, one request at a time; no retries on denial or throttling.
    for reporter,period,flow in itertools.product(("392","410","356"),("202609",),("M","X")):
        url=ct.build_url(period,reporter,"643","TOTAL",flow)
        try:
            p,m=fetch(url,500000)
            ct.validate(p,period,reporter,"643",flow,"TOTAL")
            need(len(p["data"])==1,"ambiguous total")
            row=p["data"][0]
            need(str(row.get("partner2Code"))=="0","partner2 not World")
            rows.append({k:row.get(k) for k in ("period","reporterCode","partnerCode","flowCode","cmdCode","primaryValue","cifvalue","fobvalue","isReported","isAggregate","customsCode","motCode")}|{"source_sha256":m["sha256"]})
            events.append(m|{"status":"parsed"})
        except urllib.error.HTTPError as e:
            events.append({"url":url,"status":"blocked","http_status":e.code})
            if e.code in (401,403,429):break
        except (ValueError,OSError,KeyError) as e:
            events.append({"url":url,"status":"unresolved","reason":type(e).__name__})
        time.sleep(2)
    return {"status":"parsed" if rows else "unresolved","rows":rows,"events":events,"scope":"Japan, South Korea, India reporter-side customs data via UN Comtrade; partner observations only, no conversion of CIF/FOB or national totals."}
def swiss(flow):
    suffix="IMP" if flow=="import" else "EXP"
    url=f"https://ocean.bazg.admin.ch/open-data-reports/SA_COUNTRY_{suffix}_en_v1/SA_COUNTRY_{suffix}_en_v1.csv"
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"text/csv"})
    with urllib.request.urlopen(req,timeout=35) as r:
        raw=r.read(8000001)
        need(0<len(raw)<=8000000 and urllib.parse.urlsplit(r.url).scheme=="https","response cap/protocol")
    text=raw.decode("utf-8-sig")
    dialect=csv.Sniffer().sniff(text[:12000],delimiters=",;\t")
    reader=csv.DictReader(io.StringIO(text),dialect=dialect)
    headers=reader.fieldnames or []
    need(len(headers)>=3 and len(headers)==len(set(headers)),"CSV schema")
    matches=[]
    aliases={"russia","russian federation","ru","rus","russia (russian federation)"}
    country_fields=[k for k in headers if "country" in k.casefold() or "partner" in k.casefold() or "iso" in k.casefold()]
    need(country_fields,"country field not identified")
    for row in reader:
        if any((row.get(k) or "").strip().casefold() in aliases for k in country_fields):
            need(None not in row and all(v is not None for v in row.values()),"malformed row")
            matches.append(row)
    need(matches and len(matches)<=10000,"no Russia rows or excessive scope")
    need(len({json.dumps(x,sort_keys=True) for x in matches})==len(matches),"duplicate rows")
    # Preserve publisher fields without guessing date, currency or adjustment.
    return {"status":"parsed","source":{"url":url,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"retrieved_utc":dt.datetime.now(dt.timezone.utc).isoformat()},"columns":headers,"country_fields":country_fields,"rows":matches,"scope":"Swiss customs reporter-side trade; publisher-adjusted dataset since 1997, preserve original fields. Candidate rows only; confirm units, adjustment and frequency before any numeric admission.","flow":flow}
def swiss_import():return swiss("import")
def swiss_export():return swiss("export")
def worker(task,out):
    need(task in TASKS,"task")
    out.mkdir(parents=True,exist_ok=False)
    try:r=globals()[task]()
    except urllib.error.HTTPError as e:r={"status":"blocked","http_status":e.code,"rows":[]}
    except (ValueError,OSError,KeyError,TypeError,csv.Error) as e:r={"status":"unresolved","reason":str(e)[:180],"rows":[]}
    r.update(task=task,source_sha=rev(),core_admissions=0)
    dump(out/"result.json",r)
    print(json.dumps({"task":task,"status":r["status"],"candidate_rows":len(r["rows"])}))
def collect(workspace,out):
    out.mkdir(parents=True,exist_ok=False)
    results=[]
    for task in TASKS:
        p=workspace/task/"result.json";raw=p.read_bytes();r=json.loads(raw)
        need(r["task"]==task and r["source_sha"]==rev() and r["core_admissions"]==0,"provenance mismatch")
        need(isinstance(r["rows"],list),"invalid rows")
        results.append({"task":task,"status":r["status"],"candidate_rows":len(r["rows"]),"sha256":hashlib.sha256(raw).hexdigest(),"result":r})
    summary={"provider":"circleci","source_sha":rev(),"tasks_planned":len(TASKS),"tasks_received":len(results),"candidate_rows":sum(x["candidate_rows"] for x in results),"core_admissions":0,"results":results}
    dump(out/"summary.json",summary)
    print(json.dumps({k:v for k,v in summary.items() if k!="results"}))
if __name__=="__main__":
    need(pathlib.Path.cwd()==ROOT,"repository root")
    if sys.argv[1]=="worker":worker(sys.argv[2],pathlib.Path(sys.argv[3]).resolve())
    elif sys.argv[1]=="collect":collect(pathlib.Path(sys.argv[2]).resolve(),pathlib.Path(sys.argv[3]).resolve())
    else:raise ValueError("unknown mode")
