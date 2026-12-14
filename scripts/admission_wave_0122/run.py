"""Bounded admission audit of existing sources, not automatic canonical promotion."""
import calendar,csv,hashlib,json,os,re,urllib.request,urllib.error
from decimal import Decimal,InvalidOperation
from pathlib import Path
from html.parser import HTMLParser
from collections import defaultdict,Counter
from datetime import datetime,timezone

BASE=Path("reports/block0051")
URL="https://www.census.gov/foreign-trade/balance/c4621.html"
METHOD="https://www.census.gov/foreign-trade/reference/guides/tradestatsinfo.html"
GAPS="GDP_REAL ACTIVITY_LIGHT CPI_YOY FOOD_COST FED_SPEND REG_BALANCE IND_OUTPUT GRAIN CROP_AREA REAL_INCOME RETAIL_REAL BUY_POWER EMP_RATE WAGE_MEDIAN BANK_LOANS NPL_90 OIL_OUTPUT GAS_OUTPUT REFINING PETROL_PRICE SANCTION_ACTIVE REEXPORT ANOMALY VIOLATION FED_REVENUE".split()
FORECAST="GDP_REAL CPI_YOY FOOD_COST FED_SPEND FED_REVENUE IND_OUTPUT STEEL GRAIN REAL_INCOME RETAIL_REAL OIL_OUTPUT EXPORT IMPORT".split()
RELATED={"CPI_YOY":["ROMIR_FMCG_INDEX"],"FOOD_COST":["ROMIR_FMCG_INDEX"],"OIL_OUTPUT":["IEA_CRUDE_RATE"],"GAS_OUTPUT":["EU_RU_LNG","EU_RU_PIPE"],"PETROL_PRICE":["BRENT"],"REEXPORT":["US_RU_EXPORT_MIRROR","US_RU_IMPORT_MIRROR"],"ANOMALY":["US_RU_EXPORT_MIRROR","US_RU_IMPORT_MIRROR","IN_RU_EXPORT_MIRROR","IN_RU_IMPORT_MIRROR"]}
def need(ok,msg):
    if not ok: raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def rows(name):
    with (BASE/name).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def dump(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
class Tables(HTMLParser):
    def __init__(self):
        super().__init__();self.tr=False;self.cell=False;self.buf=[];self.cells=[];self.rows=[]
    def handle_starttag(self,tag,attrs):
        if tag=="tr":self.tr=True;self.cells=[]
        if self.tr and tag in ("td","th"):self.cell=True;self.buf=[]
    def handle_data(self,data):
        if self.cell:self.buf.append(data)
    def handle_endtag(self,tag):
        if tag in ("td","th") and self.cell:
            self.cells.append(" ".join("".join(self.buf).split()));self.cell=False
        if tag=="tr" and self.tr:
            self.rows.append(self.cells);self.tr=False;self.cell=False
def parse(raw):
    p=Tables();p.feed(raw.decode("utf-8",errors="replace"));result={}
    months={calendar.month_name[i]:i for i in range(1,13)}
    for cells in p.rows:
        if len(cells)<4:continue
        m=re.fullmatch(r"([A-Za-z]+)\s+(\d{4})",cells[0])
        if not m or m[1] not in months:continue
        period=f"{int(m[2]):04d}-{months[m[1]]:02d}"
        if not "1992-01"<=period<="2026-11":continue
        try: ex,im,bal=[Decimal(s.replace(",","").replace("−","-")) for s in cells[1:4]]
        except InvalidOperation:continue
        need(all(x.is_finite() for x in (ex,im,bal)) and ex>=0 and im>=0,"nonfinite or negative trade")
        need(abs(ex-im-bal)<=Decimal("0.2"),"published balance identity")
        need(period not in result,"duplicate month")
        result[period]=(ex,im)
    need(len(result)>=12,"source did not yield monthly table")
    return result
def months(period):
    y=period[:4]
    if "-Q" in period:
        q=int(period[-1]);return [f"{y}-{m:02d}" for m in range(3*q-2,3*q+1)]
    return [period]
def retrieve(out):
    if os.environ.get("CENSUS_REPLAY_0122")=="1":
        archive=Path("data/admission_wave_0122/runs/49392614908-1")
        original=json.loads((archive/"source.json").read_text())
        raw=(archive/"census.html").read_bytes()
        need(original["status"]=="parsed" and original["sha256"]==sha(raw)=="72f4500083418fa7633f8f2ed483fa92843e482b5e02334f08543c9f88b58961","archive checksum")
        live=parse(raw)
        need(len(live)==418,"archived month count")
        meta={**original,"requests":0,"replayed_from":"49392614908-1","replayed_utc":datetime.now(timezone.utc).isoformat()}
        dump(out/"source.json",meta)
        return live,meta
    meta={"url":URL,"retrieved_utc":datetime.now(timezone.utc).isoformat(),"requests":1,"status":"blocked"}
    try:
        req=urllib.request.Request(URL,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"text/html"})
        with urllib.request.urlopen(req,timeout=45) as r:
            need(r.url.startswith("https://www.census.gov/"),"unexpected redirect")
            b=r.read(4_000_001)
        need(0<len(b)<=4_000_000,"source size")
        (out/"census.html").write_bytes(b)
        meta.update(sha256=sha(b),bytes=len(b))
        parsed=parse(b);meta.update(status="parsed",monthly_rows=len(parsed))
    except urllib.error.HTTPError as e:meta["reason"]="HTTP_"+str(e.code);parsed={}
    except (OSError,ValueError,InvalidOperation) as e:meta["reason"]=type(e).__name__+":"+str(e)[:200];parsed={}
    dump(out/"source.json",meta);return parsed,meta
def main():
    run=os.environ["GITHUB_RUN_ID"];need(run.isdigit(),"run")
    out=Path("data/admission_wave_0122/runs")/(run+"-1");out.mkdir(parents=True,exist_ok=False)
    t1=rows("table1.csv");core={r["code"]:r for r in t1};need(len(core)==38,"catalog")
    periods=list(t1[0])[10:];need(len(periods)==183,"calendar")
    lineage=rows("lineage.csv");local={}
    for r in lineage:
        if r["code"] in ("US_RU_EXPORT_MIRROR","US_RU_IMPORT_MIRROR"):
            key=(r["code"],r["period"]);need(key not in local and r["unit"]=="млн дол. США" and r["source"]==URL,"lineage unit/duplicate/source")
            v=Decimal(r["value"]);need(v.is_finite() and v>=0,"lineage value")
            local[key]=v
    mappings={"EXPORT":("US_RU_EXPORT_MIRROR",1,"US general import customs value; mirror of RF exports to US"),"IMPORT":("US_RU_IMPORT_MIRROR",0,"US exports FAS; mirror of RF imports from US")}
    # Select recent periods with complete saved monthly data in both directions, only missing core cells.
    eligible=[p for p in periods if all(not core[k][p].strip() and all((v[0],m) in local for m in months(p)) for k,v in mappings.items())]
    selected=eligible[-102:];need(len(selected)==102,"insufficient eligible trade periods")
    live,source=retrieve(out)
    tasks=[];candidates=[]
    for p in selected:
        for code,(saved_code,col,valuation) in mappings.items():
            mm=months(p);saved=sum(local[saved_code,m] for m in mm)*1000
            item={"id":f"trade_{code}_{p}","kind":"admission_review","code":code,"period":p,"geography":"US partner only","unit":"thousand USD","valuation":valuation,"saved_value":str(saved),"source_url":URL,"source_sha256":source.get("sha256",""),"core_admitted":False}
            if all(m in live for m in mm):
                # Compare each month separately, not just offsetting sums.
                fresh=sum(live[m][col] for m in mm)*1000
                discrepancies=[m for m in mm if live[m][col]!=local[saved_code,m]]
                item.update(fresh_value=str(fresh),different_months=discrepancies,status="source_match_scope_review" if not discrepancies else "revision_requires_review")
                candidates.append({k:item[k] for k in ("id","code","period","geography","unit","valuation","saved_value","fresh_value","source_url","source_sha256","status","core_admitted")})
            else:item.update(status="source_unavailable_or_incomplete",missing_source_months=[m for m in mm if m not in live])
            tasks.append(item)
    tasks.append({"id":"trade_method_gate","kind":"admission_review","status":"scope_review_required","source_url":METHOD,"reason":"US-reported partner-only values; FAS/general import customs basis not interchangeable with national RF trade or other valuation bases. Explicit scope and valuation decision required; no automatic canonical promotion.","core_admitted":False})
    gaps={r["code"]:r for r in rows("gaps.csv") if r["layer"]=="catalog"}
    for code in GAPS:
        r=gaps[code];need(int(r["missing"])>0 and int(r["filled"])+int(r["missing"])==int(r["expected"]),"gap identity")
        matching=[x for x in lineage if x["code"]==code]
        related=[x for x in lineage if x["code"] in RELATED.get(code,[])]
        tasks.append({"id":"source_passport_"+code,"kind":"gap_source_review","code":code,"missing":int(r["missing"]),"source_hint":r["source_or_candidate"],"exact_code_lineage_rows":len(matching),"related_non_equivalent_codes":sorted({x["code"] for x in related}),"related_source_urls":sorted({x["source"] for x in related}),"status":"source_passport_missing" if not matching else "existing_lineage_requires_scope_review","reason":"Local source inventory only; hint or related series is not verified equivalent evidence.","core_admitted":False})
    t2,t3,t4=[rows(f"table{i}.csv") for i in (2,3,4)]
    for code in FORECAST:
        for h in (3,6):
            sets=[[r for r in t if r["code"]==code and r["layer"]=="catalog" and r["horizon_months"]==str(h)] for t in (t2,t3,t4)]
            need(all(sets),"forecast rows absent")
            statuses=[sorted({r.get("status",r.get("status_or_reason","")) for r in s}) for s in sets]
            has_prediction=any(r.get("forecast","").strip() for r in sets[0])
            tasks.append({"id":f"forecast_{code}_{h}","kind":"forecast_review","code":code,"horizon_months":h,"core_filled":int(core[code]["filled"]),"rows_per_table":[len(s) for s in sets],"statuses":statuses,"has_forecast_value":has_prediction,"status":"forecast_status_reviewed","limitation":"Status and availability audit only; no new prediction or historical vintage test.","core_admitted":False})
    need(len(tasks)==256 and len({t["id"] for t in tasks})==256 and not any(t["core_admitted"] for t in tasks),"task identity")
    dump(out/"tasks.json",tasks)
    cols=["id","code","period","geography","unit","valuation","saved_value","fresh_value","source_url","source_sha256","status","core_admitted"]
    with (out/"trade_candidates.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(candidates)
    summary={"logical_tasks":len(tasks),"categories":dict(Counter(t["kind"] for t in tasks)),"statuses":dict(Counter(t["status"] for t in tasks)),"trade_candidate_rows":len(candidates),"source":source,"core_admissions":0,"core_filled_at_input":sum(int(r["filled"]) for r in t1),"core_confirmed_at_input":sum(int(r["confirmed"]) for r in t1),"core_expected":sum(int(r["expected"]) for r in t1),"selected_periods":[selected[0],selected[-1]],"input_sha256":{n:sha((BASE/n).read_bytes()) for n in ("table1.csv","table2.csv","table3.csv","table4.csv","gaps.csv","lineage.csv")},"limitations":"256 logical checks in one runner, not 256 GitHub jobs; source matches do not establish canonical scope; no additional paid API; no new forecasts."}
    dump(out/"summary.json",summary);print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__":main()
