"""Bounded economic source adapter. Research candidates only; no core admission."""
import csv, datetime as dt, hashlib, json, os, pathlib, re, sys
import urllib.request, urllib.error, urllib.parse
from decimal import Decimal

BASE = "https://energyandcleanair.org/"
METRICS = {
    "fossil_export_revenue": ("EUR_million_per_day", r"fossil fuel export revenues[^.]{0,180}?\bEUR\s+([0-9.]+)\s+mn per day"),
    "crude_export_revenue": ("EUR_million_per_day", r"crude oil export revenues[^.]{0,180}?\bEUR\s+([0-9.]+)\s+mn per day"),
    "seaborne_products_revenue": ("EUR_million_per_day", r"revenue from seaborne oil product exports[^.]{0,180}?\bEUR\s+([0-9.]+)\s+mn per day"),
    "lng_export_revenue": ("EUR_million_per_day", r"LNG export revenues[^.]{0,180}?\bEUR\s+([0-9.]+)\s+mn per day"),
    "oil_products_and_crude_revenue": ("USD_billion_per_month", r"(?:crude oil and oil product|oil) export revenues[^\n]{0,200}?\bto\s+\$([0-9]+(?:\.[0-9]+)?)\s+billion"),
    "total_oil_export_volume": ("million_barrels_per_day", r"total (?:Russian crude oil and oil product )?exports? (?:volumes )?[^\n]{0,200}?\b(?:at|to)\s+([0-9]+(?:\.[0-9]+)?)\s+(?:million barrels per day|mb/d)"),
}
SOURCES = [
    ("CREA","2026-10",BASE+"october-2026-monthly-analysis-of-russian-fossil-fuel-exports-and-sanctions/",{"fossil_export_revenue":"754","crude_export_revenue":"449","seaborne_products_revenue":"85","lng_export_revenue":"77"}),
    ("CREA","2026-11",BASE+"november-2026-monthly-analysis-of-russian-fossil-fuel-exports-and-sanctions/",{"fossil_export_revenue":"689","crude_export_revenue":"327","seaborne_products_revenue":"129","lng_export_revenue":"86"}),
    ("KSE","2026-08","https://sanctions.kse.ua/en/russia-s-oil-export-volumes-fell-to-their-lowest-level-since-2018-while-higher-prices-lifted-export-revenues-by-just-0-3-bn/",{"oil_products_and_crude_revenue":"13.9","total_oil_export_volume":"6.4"}),
    ("KSE","2026-09","https://institute.kse.ua/news/russian-oil-tracker-october-2026-despite-multi-year-low-export-volumes-higher-global-prices-lifted-russias-oil-export-revenues-by-25/",{"oil_products_and_crude_revenue":"17.7","total_oil_export_volume":"6.5"}),
    ("KSE","2026-10","https://institute.kse.ua/news/russian-oil-tracker-november-2026-russias-oil-export-revenues-rose-to-21-1-billion-on-higher-global-prices-even-as-export-volumes-remained-below-last-year/",{"oil_products_and_crude_revenue":"21.1"}),
]
FIELDS = ["provider","period","metric","value","unit","source_url","retrieved_utc","markdown_sha256","classification","core_admitted"]
class Stop(Exception): pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def normalize(md):
    return re.sub(r"\s+"," ",md.replace("**","").replace("__","").replace("\u00a0"," "))

def extract(md, expected):
    normalized = normalize(md)
    result, rejected = {}, []
    for metric, anchor in expected.items():
        unit, pattern = METRICS[metric]
        values = {Decimal(v) for v in re.findall(pattern, normalized, re.I)}
        # Refuse ambiguity and revision drift, rather than accepting a number
        # supplied by the manifest when the retrieved page did not support it.
        if values == {Decimal(anchor)}:
            result[metric] = (str(next(iter(values))), unit)
        else:
            rejected.append(metric)
    return result,rejected

def same_page(actual,expected):
    a,b = urllib.parse.urlsplit(actual or ""),urllib.parse.urlsplit(expected)
    return a.scheme=="https" and a.hostname==b.hostname and a.path.rstrip("/")==b.path.rstrip("/")

def acquire(key,url):
    req=urllib.request.Request("https://api.firecrawl.dev/v2/scrape",
        data=json.dumps({"url":url,"formats":["markdown"],"onlyMainContent":True}).encode(),
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},method="POST")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=65) as resp:
            raw=resp.read(4_000_001)
            if len(raw)>4_000_000: raise ValueError("response_too_large")
            obj=json.loads(raw)
    except urllib.error.HTTPError as e:
        if e.code in (401,402,403,429): raise Stop("api_http_"+str(e.code)) from None
        raise ValueError("api_http_"+str(e.code)) from None
    except (OSError,UnicodeError,json.JSONDecodeError):
        raise ValueError("network_or_json_failure") from None
    if not isinstance(obj,dict) or obj.get("success") is not True:
        raise Stop("api_unsuccessful")
    data=obj.get("data")
    if not isinstance(data,dict): raise ValueError("no_data")
    meta=data.get("metadata")
    md=data.get("markdown")
    if not isinstance(meta,dict) or meta.get("statusCode")!=200 or meta.get("error") or data.get("warning") or obj.get("warning"):
        raise ValueError("source_status_or_warning")
    if not same_page(meta.get("sourceURL"),url) or not same_page(meta.get("url"),url):
        raise ValueError("source_url_mismatch")
    if not isinstance(md,str) or len(md)<300: raise ValueError("empty_or_short_markdown")
    return md

def self_test():
    a="Russia’s fossil fuel export revenues increased to EUR 754 mn per day."
    assert extract(a,{"fossil_export_revenue":"754"})[0]["fossil_export_revenue"][0]=="754"
    assert not extract(a,{"fossil_export_revenue":"755"})[0]
    assert not extract(a+" Russia’s fossil fuel export revenues fell to EUR 689 mn per day.",{"fossil_export_revenue":"754"})[0]
    assert not extract("nothing",{"fossil_export_revenue":"754"})[0]
    b="Russia’s oil export revenues increased by just $0.3 billion to $13.9 billion."
    # Decimal points in changes should not break the capture.
    assert extract(b,{"oil_products_and_crude_revenue":"13.9"})[0]
    assert same_page("https://example.com/path/","https://example.com/path")
    assert not same_page("https://example.com/other","https://example.com/path")
    assert not same_page("http://example.com/path","https://example.com/path")
    print("offline tests passed")

def main():
    if sys.argv[1:]==["--self-test"]: return self_test()
    key=os.environ.get("FIRECRAWL_API_KEY","")
    if not key: raise SystemExit("Missing FIRECRAWL_API_KEY")
    out=pathlib.Path("firecrawl-output"); out.mkdir(exist_ok=False)
    rows,tasks,halt=[],[],None
    for provider,period,url,expected in SOURCES:
        task={"provider":provider,"period":period,"source_url":url,"expected_metrics":list(expected),"core_admissions":0}
        tasks.append(task)
        if halt:
            task.update(status="skipped",reason=halt);continue
        try:
            md=acquire(key,url)
            stamp=dt.datetime.now(dt.timezone.utc).isoformat()
            digest=hashlib.sha256(md.encode()).hexdigest()
            values,rejected=extract(md,expected)
            task.update(status="verified_candidates" if not rejected else "partial",retrieved_utc=stamp,markdown_sha256=digest,markdown_chars=len(md),rows=len(values),rejected_metrics=rejected)
            for metric,(value,unit) in values.items():
                rows.append(dict(provider=provider,period=period,metric=metric,value=value,unit=unit,source_url=url,retrieved_utc=stamp,markdown_sha256=digest,classification="published_estimate_candidate",core_admitted="false"))
        except Stop as e:
            halt=str(e);task.update(status="failed",reason=halt)
        except ValueError as e:
            task.update(status="failed",reason=str(e) if str(e) in ("response_too_large","network_or_json_failure","no_data","source_status_or_warning","source_url_mismatch","empty_or_short_markdown") or re.fullmatch(r"api_http_[0-9]{3}",str(e)) else "invalid_response")
    assert len({(r["provider"],r["period"],r["metric"]) for r in rows})==len(rows)
    with (out/"candidates.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
    report={"planned":len(SOURCES),"attempted":sum(t["status"]!="skipped" for t in tasks),"source_complete":sum(t["status"]=="verified_candidates" for t in tasks),"candidate_rows":len(rows),"core_admissions":0,"stop_reason":halt,"tasks":tasks,"candidate_sha256":hashlib.sha256((out/"candidates.csv").read_bytes()).hexdigest(),"limitations":"Publisher estimates, not observed cash receipts or government revenue; publication versions may differ, do not combine CREA and KSE or silently reconcile revisions. No claim of upstream independence established. No full article content stored."}
    (out/"summary.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("Economic candidates:",len(rows),"complete sources:",report["source_complete"],"requests:",report["attempted"])

if __name__=="__main__": main()
