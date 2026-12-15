"""Recover numbers from previously archived, hashed publisher responses; no network."""
import csv,json,hashlib,pathlib,unicodedata,os
from decimal import Decimal
R=pathlib.Path(".")
source=R/"data/brazil_historical_api/runs/49632174022-1"
manifest=json.loads((source/"summary.json").read_text())
assert manifest["received"]==6
out=R/"data/brazil_historical_recovery/runs"/(os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]);out.mkdir(parents=True)
monthly=[];quarters=[];coverage=[]
for report in manifest["results"]:
    year=report["year"];p=source/str(year)/"raw.json";raw=p.read_bytes();h=hashlib.sha256(raw).hexdigest()
    assert h==report["raw_sha256"]
    obj=json.loads(raw);assert obj["success"] is True
    data=obj["data"];assert isinstance(data,list)
    values={}
    for r in data:
        name="".join(c for c in unicodedata.normalize("NFKD",r["country"].lower()) if not unicodedata.combining(c))
        assert name=="russia" and r["year"]==year
        month=int(r["monthNumber"]);assert 1<=month<=12 and month not in values
        v=Decimal(r["metricFOB"]);assert v.is_finite() and v>=0 and v==v.to_integral_value()
        values[month]=v
        monthly.append({"period":f"{year}-{month:02d}","reporter":"Brazil","origin":"Russia","flow":"import","valuation":"FOB","value_usd":str(v),"source_sha256":h,"source_url":report["url"],"source_path":str(p)})
    coverage.append({"year":year,"months":sorted(values),"missing":[m for m in range(1,13) if m not in values],"status":"publisher_rows" if values else "empty_not_zero"})
    if year>=1992:
        for n in range(1,5):
            mm=list(range(3*n-2,3*n+1))
            if all(m in values for m in mm):
                quarters.append({"code":"EXPORT","period":f"{year}-Q{n}","geography":"Brazil partner only","valuation":"FOB","value_thousand_usd":str(sum(values[m] for m in mm)/1000),"source_sha256":h,"status":"review_required","core_admitted":"false"})
def write(name,rows):
    assert rows
    with (out/name).open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(sorted(rows,key=lambda r:r["period"]))
write("monthly.csv",monthly);write("candidates.csv",quarters)
s={"monthly_rows":len(monthly),"candidate_quarters":len(quarters),"coverage":coverage,"source_run":49632174022,"network_requests":0,"core_admissions":0,"limitation":"FOB Brazil mirror only. Historical territorial and methodology comparability review required before canonical admission."}
(out/"summary.json").write_text(json.dumps(s,ensure_ascii=False,indent=2)+"\n");print(json.dumps(s))
