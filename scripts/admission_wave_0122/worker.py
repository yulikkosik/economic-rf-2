"""256 distinct admission/quality checks in one bounded public runner.
No automatic core promotion; Census valuation differs from the catalog.
"""
import csv, json, gzip, hashlib, pathlib, re, urllib.request, urllib.parse
from html.parser import HTMLParser
from decimal import Decimal
from datetime import datetime, timezone
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from calendar import month_name

B=pathlib.Path("reports/block0051")
RAW=pathlib.Path("data/bulk_ingest/runs/49280563583-1/census")
CAND=pathlib.Path("data/dispatcher/runs/49291494139-1/trade_candidates/core_trade_candidates.csv")
URL="https://www.census.gov/foreign-trade/balance/c4621.html"
METHOD="https://www.census.gov/foreign-trade/reference/guides/tradestatsinfo.html"
OUT=pathlib.Path("wave-output")
def need(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p,delimiter=","):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f,delimiter=delimiter))
def save(p,j):p.write_text(json.dumps(j,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
class Rows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[];self.row=None;self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=="tr":self.row=[];self.cell=None
        elif tag in ("td","th") and self.row is not None:self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()));self.cell=None
        elif tag=="tr" and self.row is not None:
            self.rows.append(self.row);self.row=None;self.cell=None
MONTHS={m:i for i,m in enumerate(month_name) if i}
def number(s):
    v=Decimal(s.replace(",",""))
    need(v.is_finite() and v>=0,"invalid trade value")
    return v
def parse(raw):
    h=Rows();h.feed(raw.decode("utf-8",errors="strict"))
    out={}
    for row in h.rows:
        if not row:continue
        m=re.fullmatch(r"([A-Za-z]+)\s+(\d{4})",row[0])
        if not m or m.group(1) not in MONTHS:continue
        need(len(row)>=4,"short trade row")
        p=f"{m.group(2)}-{MONTHS[m.group(1)]:02d}"
        need("1992-01"<=p<="2026-12" and p not in out,"duplicate or out-of-range month")
        out[p]={"IMPORT":number(row[1]),"EXPORT":number(row[2])}
    need(len(out)>=400,"unexpected source coverage")
    need("1992-01" in out and "2026-10" in out,"source endpoints")
    return out
def months(p):
    if "-Q" not in p:return [p]
    y,q=p.split("-Q");q=int(q)
    return [f"{y}-{m:02d}" for m in range(3*q-2,3*q+1)]
def thousand(data,code,p):
    ms=months(p)
    if not all(m in data for m in ms):return None
    return sum((data[m][code] for m in ms),Decimal(0))*1000
def main():
    OUT.mkdir(exist_ok=False)
    facts=read(B/"table1.csv");catalog=read(pathlib.Path("data/catalog.csv"),"|")
    cat={x["code"]:x for x in catalog};fact={x["code"]:x for x in facts}
    gap={x["code"]:x for x in read(B/"gaps.csv") if x["layer"]=="catalog"}
    lineage=read(B/"lineage.csv");quarantine=read(B/"quarantine.csv")
    candidates=read(CAND);old=read(RAW/"data.csv")
    oldmap={r["period"]:{"IMPORT":number(r["us_exports_to_ru_million_usd"]),"EXPORT":number(r["us_imports_from_ru_million_usd"])} for r in old}
    need(len(oldmap)==len(old)==418,"archived monthly coverage")
    need(len(fact)==len(cat)==38 and sum(int(x["filled"]) for x in facts)==167,"baseline")
    keys={(r["code"],r["period"]):r for r in candidates}
    need(len(keys)==len(candidates)==356 and all(r["partner"]=="USA" and r["unit"]=="thousand USD" for r in candidates),"candidate keys")
    periods=sorted({r["period"] for r in candidates},key=lambda p:months(p)[-1])[-102:]
    need(len(periods)==102 and all((c,p) in keys for p in periods for c in ["EXPORT","IMPORT"]),"planned periods")
    source={"url":URL,"methodology_url":METHOD,"retrieved_utc":datetime.now(timezone.utc).isoformat(),"requests":1}
    live=None
    try:
        req=urllib.request.Request(URL,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"text/html"})
        with urllib.request.urlopen(req,timeout=60) as resp:
            u=urllib.parse.urlsplit(resp.url);need(u.scheme=="https" and u.hostname=="www.census.gov" and u.path==urllib.parse.urlsplit(URL).path,"redirect outside source")
            raw=resp.read(2_000_001);need(0<len(raw)<=2_000_000,"size cap")
        live=parse(raw)
        source.update(status="parsed",sha256=hashlib.sha256(raw).hexdigest(),months=len(live),bytes=len(raw))
        with gzip.open(OUT/"census_snapshot.html.gz","wb") as gz:gz.write(raw)
    except Exception as e:
        source.update(status="blocked",reason=type(e).__name__+":"+str(e)[:160])
    save(OUT/"source.json",source)
    # 25 named core indicators, no wage-arrears overlap. Review retained
    # evidence and distinguish "no matching evidence" from "source disproved".
    priorities="GDP_REAL ACTIVITY_LIGHT CPI_YOY FOOD_COST FED_SPEND REG_BALANCE IND_OUTPUT GRAIN CROP_AREA REAL_INCOME RETAIL_REAL BUY_POWER EMP_RATE WAGE_MEDIAN BANK_LOANS NPL_90 OIL_OUTPUT GAS_OUTPUT REFINING PETROL_PRICE SANCTION_ACTIVE CORP_FAILURES CORP_DEBT BANK_LCR FED_REVENUE".split()
    forecasts="GDP_REAL CPI_YOY FOOD_COST FED_SPEND REG_BALANCE IND_OUTPUT GRAIN REAL_INCOME RETAIL_REAL BANK_LOANS NPL_90 FED_REVENUE CORP_FAILURES".split()
    modeltables={n:read(B/f"table{n}.csv") for n in (2,3,4)}
    # The results are disjoint check units, not new observations.
    tasks=[("trade",c,p) for p in periods for c in ("EXPORT","IMPORT")]
    tasks += [("method","EXPORT_IMPORT","USA")]
    tasks += [("passport",c,"") for c in priorities]
    tasks += [("forecast",c,str(h)) for c in forecasts for h in (3,6)]
    need(len(tasks)==len(set(tasks))==256,"task plan")
    def run(t):
        kind,c,p=t
        j={"id":":".join(t),"kind":kind,"code":c,"period_or_horizon":p,"core_admitted":False}
        if kind=="trade":
            v=Decimal(keys[c,p]["value"]);a=thousand(oldmap,c,p)
            b=thousand(live,c,p) if live is not None else None
            j.update(archived_candidate=str(v),archived_recomputed=str(a) if a is not None else None,source_recomputed=str(b) if b is not None else None,unit="thousand USD",partner="USA",source_url=URL,valuation="US general imports customs value" if c=="EXPORT" else "US exports FAS",scope="partner-reported, not RF FOB/CIF")
            j["status"]="archive_mismatch" if a!=v else "source_unavailable" if b is None else "matched_source_auxiliary_only" if b==v else "source_revision_or_mismatch"
        elif kind=="method":
            j.update(status="blocked_definition",source_url=METHOD,reason="Catalog requires Russia-side FOB exports and CIF imports. US customs value excludes international freight and insurance; US exports use FAS. No validated conversion or shipment-level adjustments. Independent partner values stay auxiliary.",catalog_export=cat["EXPORT"]["meaning"],catalog_import=cat["IMPORT"]["meaning"])
        elif kind=="passport":
            x=cat[c];f=fact[c];g=gap[c]
            l=[r for r in lineage if r["code"]==c]
            q=[r for r in quarantine if r["code"]==c]
            need(int(g["missing"])==int(f["expected"])-int(f["filled"]),"gap reconciliation "+c)
            j.update(status="blocked_no_exact_lineage" if not l else "requires_provenance_review",definition=x["meaning"],unit=x["unit"],geography=x["geography"],frequency=x["frequency"],catalog_source_suggestions=x["sources"],acceptance_checks=x["checks"],missing_cells=int(g["missing"]),matching_lineage_rows=len(l),quarantine_rows=len(q),quarantine_sources=[{"period":z["period"],"source":z["source"],"reason":z["reason"]} for z in q],limitation="Review of retained canonical evidence, not an external source search or proof that a source does not exist.")
        else:
            a={n:[r for r in tab if r["layer"]=="catalog" and r["code"]==c and r["horizon_months"]==p] for n,tab in modeltables.items()}
            need(all(len(v)==1 for v in a.values()),"forecast gate row "+c+p)
            need(a[2][0]["status"]=="blocked" and not a[2][0]["forecast"] and a[3][0]["status_or_reason"].startswith("blocked") and not a[3][0]["actual"] and not a[3][0]["prediction"] and a[4][0]["status"]=="blocked" and not a[4][0]["holdout_mae"],"unsupported forecast "+c+p)
            j.update(status="blocked_correctly",missing_cells=int(gap[c]["missing"]),reason=a[2][0]["limitation"])
        return j
    with ThreadPoolExecutor(max_workers=20) as pool:
        results=list(pool.map(run,tasks))
    need(len(results)==256 and len({x["id"] for x in results})==256 and not any(x["core_admitted"] for x in results),"result identity")
    save(OUT/"results.json",results)
    summary={"planned":256,"completed":len(results),"logical_workers":20,"server_jobs":1,"groups":dict(Counter(x["kind"] for x in results)),"statuses":dict(Counter(x["status"] for x in results)),"source":source,"core_before":167,"core_after":167,"core_new":0,"confirmed_before":2,"confirmed_after":2,"expected":6230,"input_sha256":{str(p):sha(p) for p in [B/"table1.csv",B/"table2.csv",B/"table3.csv",B/"table4.csv",B/"gaps.csv",B/"lineage.csv",B/"quarantine.csv",CAND,RAW/"data.csv",pathlib.Path("data/catalog.csv")]},"limitations":"All results are checks; even matched partner values remain auxiliary. 25 passport checks inspect existing evidence; 26 check blocked forecast states. No automatic admission."}
    save(OUT/"summary.json",summary)
    print(json.dumps({k:v for k,v in summary.items() if k!="input_sha256"},ensure_ascii=False))
if __name__=="__main__":main()
