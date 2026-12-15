"""Recover missing December FOB values, preserving previous snapshot."""
import csv,json,hashlib,os,urllib.request,urllib.error,urllib.parse,unicodedata
from pathlib import Path
from decimal import Decimal,InvalidOperation
from datetime import datetime,timezone
URL="https://api-comexstat.mdic.gov.br/general?language=pt"
PAYLOAD={"flow":"import","monthDetail":True,"period":{"from":"1997-12","to":"2025-12"},"filters":[{"filter":"country","values":[676]}],"details":["country"],"metrics":["metricFOB"]}
def dump(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def need(c,m):
    if not c:raise ValueError(m)
def country(s):return "".join(c for c in unicodedata.normalize("NFKD",str(s).lower()) if not unicodedata.combining(c)).strip()
def main():
    run=os.environ["GITHUB_RUN_ID"];need(run.isdigit(),"run id")
    out=Path("data/brazil_december_0126/runs")/(run+"-1");out.mkdir(parents=True,exist_ok=False)
    meta={"status":"blocked","requests":1,"url":URL,"payload":PAYLOAD,"retrieved_utc":datetime.now(timezone.utc).isoformat(),"methodology":"https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/perguntas-frequentes-faq","core_admissions":0}
    vals={}
    try:
        req=urllib.request.Request(URL,data=json.dumps(PAYLOAD).encode(),headers={"Content-Type":"application/json","Accept":"application/json","User-Agent":"EconomicRFResearch/1.0"},method="POST")
        with urllib.request.urlopen(req,timeout=90) as r:
            need(urllib.parse.urlsplit(r.url).hostname=="api-comexstat.mdic.gov.br" and urllib.parse.urlsplit(r.url).scheme=="https","unexpected redirect")
            raw=r.read(2_000_001)
        need(0<len(raw)<=2_000_000,"size")
        (out/"raw.json").write_bytes(raw);meta["raw_sha256"]=hashlib.sha256(raw).hexdigest()
        obj=json.loads(raw);data=obj.get("data");need(isinstance(data,dict) and isinstance(data.get("list"),list),"schema")
        meta["reported_count"]=len(data["list"])
        for r in data["list"]:
            need(country(r.get("country")) in ("russia","federacao russa","russia, federacao da","russia, federacao de"),"unexpected origin: "+str(r.get("country")))
            y,m=int(r["year"]),int(r["monthNumber"]);need(1<=m<=12,"month")
            p=f"{y:04d}-{m:02d}";need("1997-12"<=p<="2025-12" and p not in vals,"period scope/duplicate")
            v=Decimal(str(r["metricFOB"]));need(v.is_finite() and v>=0 and v==v.to_integral_value(),"FOB USD value")
            vals[p]=v
        need(bool(vals),"empty result")
        previous={r["period"]:Decimal(r["value_usd"]) for r in csv.DictReader(Path("data/brazil_fob_0124/runs/49394313815-1/monthly.csv").open(encoding="utf-8"))}
        need(len(previous)==330 and not any(p.endswith("-12") for p in previous),"previous scope")
        meta["overlap_count"]=sum(p in previous for p in vals)
        meta["overlap_mismatches"]=[p for p in vals if p in previous and vals[p]!=previous[p]]
        need(not meta["overlap_mismatches"],"previous vintage mismatch; no silent overwrite")
        vals={p:v for p,v in vals.items() if p.endswith("-12") and p not in previous}
        need(bool(vals),"no new December values")
        meta.update(status="parsed",monthly_rows=len(vals),first=min(vals),last=max(vals))
        cells=[]
        for y in range(1997,2027):
            if y<2022:
                for q in range(1,5):
                    mm=[f"{y}-{m:02d}" for m in range(3*q-2,3*q+1)]
                    if all(m in vals for m in mm):cells.append((f"{y}-Q{q}",sum(vals[m] for m in mm)))
            else:
                for m in range(1,13):
                    p=f"{y}-{m:02d}"
                    if p in vals:cells.append((p,vals[p]))
        with (out/"monthly.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.writer(f);w.writerow(["period","reporter","origin","flow","valuation","value_usd","source_sha256"])
            for p,v in sorted(vals.items()):w.writerow([p,"Brazil","Russia","import","FOB",str(v),meta["raw_sha256"]])
        with (out/"candidates.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.writer(f);w.writerow(["code","period","geography","valuation","value_thousand_usd","status","core_admitted"])
            for p,v in cells:w.writerow(["EXPORT",p,"Brazil partner only","FOB",str(v/1000),"primary_partner_import_FOB_mirror",False])
        meta["candidate_cells"]=len(vals)
        meta["december_expected"]=29
        meta["december_missing"]=[f"{y}-12" for y in range(1997,2026) if f"{y}-12" not in vals]
        meta["status"]="parsed"
    except urllib.error.HTTPError as e:meta["reason"]="HTTP_"+str(e.code)
    except (OSError,ValueError,TypeError,KeyError,InvalidOperation) as e:meta["reason"]=type(e).__name__+":"+str(e)[:200]
    dump(out/"summary.json",meta);print(json.dumps(meta,ensure_ascii=False))
if __name__=="__main__":main()
