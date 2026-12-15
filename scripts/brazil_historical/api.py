"""Retrieve explicit FOB import values from Brazil's primary customs statistics."""
import sys,csv,json,hashlib,os,urllib.request,urllib.error,urllib.parse,unicodedata
from pathlib import Path
from decimal import Decimal,InvalidOperation
from datetime import datetime,timezone
URL="https://api-comexstat.mdic.gov.br/historical-data?language=pt"
YEAR=int(sys.argv[1]); assert 1991<=YEAR<=1996
PAYLOAD={"flow":"import","monthDetail":True,"period":{"from":f"{YEAR}-01","to":f"{YEAR}-12"},"filters":[{"filter":"country","values":[676]}],"details":["country"],"metrics":["metricFOB"]}
def dump(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def need(c,m):
    if not c:raise ValueError(m)
def country(s):return "".join(c for c in unicodedata.normalize("NFKD",str(s).lower()) if not unicodedata.combining(c)).strip()
def main():
    run=os.environ["GITHUB_RUN_ID"];need(run.isdigit(),"run id")
    out=Path("api-output");out.mkdir(parents=True,exist_ok=False)
    meta={"year":YEAR,"status":"blocked","requests":1,"url":URL,"payload":PAYLOAD,"retrieved_utc":datetime.now(timezone.utc).isoformat(),"methodology":"https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/perguntas-frequentes-faq","core_admissions":0}
    vals={}
    try:
        req=urllib.request.Request(URL,data=json.dumps(PAYLOAD).encode(),headers={"Content-Type":"application/json","Accept":"application/json","User-Agent":"EconomicRFResearch/1.0"},method="POST")
        with urllib.request.urlopen(req,timeout=90) as r:
            need(urllib.parse.urlsplit(r.url).hostname=="api-comexstat.mdic.gov.br" and urllib.parse.urlsplit(r.url).scheme=="https","unexpected redirect")
            raw=r.read(2_000_001)
        need(0<len(raw)<=2_000_000,"size")
        (out/"raw.json").write_bytes(raw);meta["raw_sha256"]=hashlib.sha256(raw).hexdigest()
        obj=json.loads(raw);need(obj.get("success") is True,"publisher did not confirm successful query");data=obj.get("data");data=data.get("list") if isinstance(data,dict) else data;need(isinstance(data,list),"schema")
        meta["reported_count"]=len(data)
        for r in data:
            need(country(r.get("country")) in ("russia","federacao russa","russia, federacao da","russia, federacao de"),"unexpected origin: "+str(r.get("country")))
            y,m=int(r["year"]),int(r["monthNumber"]);need(1<=m<=12,"month")
            p=f"{y:04d}-{m:02d}";need(f"{YEAR}-01"<=p<=f"{YEAR}-12" and p not in vals,"period scope/duplicate")
            v=Decimal(str(r["metricFOB"]));need(v.is_finite() and v>=0 and v==v.to_integral_value(),"FOB USD value")
            vals[p]=v
        if not vals:
            meta.update(status="empty_result_not_zero",monthly_rows=0,candidate_cells=0)
            dump(out/"summary.json",meta);print(json.dumps(meta,ensure_ascii=False));return
        meta.update(status="parsed",monthly_rows=len(vals),first=min(vals),last=max(vals))
        cells=[]
        for y in range(max(YEAR,1992),YEAR+1):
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
        meta["candidate_cells"]=len(cells)
        meta["scope"]="Brazil import FOB mirror only; 1991 excluded pending territorial review"
    except urllib.error.HTTPError as e:meta["reason"]="HTTP_"+str(e.code)
    except (OSError,ValueError,TypeError,KeyError,InvalidOperation) as e:meta["reason"]=type(e).__name__+":"+str(e)[:200]
    dump(out/"summary.json",meta);print(json.dumps(meta,ensure_ascii=False))
if __name__=="__main__":main()
