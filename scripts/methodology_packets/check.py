"""Independently reproduce candidate rows against original archived extracts."""
import csv,json,hashlib,pathlib,os,re
from decimal import Decimal
from collections import Counter
def load(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def rows(p):
    with p.open(newline="",encoding="utf-8-sig") as f:return list(csv.DictReader(f))
task=json.loads(os.environ["TASK"])
p=pathlib.Path(task["path"]);meta=load(p/"passport.json")
assert task["task"]==meta["task"] and sha(p/"observations.csv")==meta["observations_sha256"]
for e in meta["evidence"]:assert sha(pathlib.Path(e["path"]))==e["sha256"]
source=next(pathlib.Path(e["path"]) for e in meta["evidence"] if e["path"].endswith(".csv"))
raw=rows(source);candidates=rows(p/"observations.csv")
assert len(candidates)==meta["records"]
kind=meta["type"];verified=[];reasons=Counter()
seen=set()
for r in candidates:
    v=Decimal(r["value"]);assert v.is_finite()
    if kind=="agriculture":
        key=(r["commodity"],r["attribute"],r["marketing_year"],r["unit_as_published"])
        assert key not in seen and v>=0
        for n in r["source_rows"].split(";"):
            i=int(n);assert 1<=i<=len(raw);a=raw[i-1]
            assert a["Commodity_Description"]==r["commodity"] and a["Attribute_Description"]==r["attribute"] and int(a["Market_Year"])==int(r["marketing_year"])
            assert int(a["Calendar_Year"])==int(r["vintage_year"]) and int(a["Month"])==int(r["vintage_month"])
            assert a["Unit_Description"]==r["unit_as_published"] and Decimal(a["Value"])==v
        why=["independence_unresolved","marketing_year_not_calendar_year","actual_vs_forecast_unresolved"]
        if r["attribute"]=="Area Harvested":why.append("harvested_not_sown")
        if r["commodity"]=="Rice, Milled":why.append("milled_not_raw_harvest")
        if r["attribute"]=="Production":why.append("commodity_component_not_national_cleaned_grain")
        period=r["marketing_year"];unit=r["unit_as_published"];metric=r["commodity"]+"/"+r["attribute"]
    else:
        key=(r["series"],r["period"],r["frequency"])
        assert key not in seen
        i=int(r["source_row"]);assert 1<=i<=len(raw);a=raw[i-1]
        assert a["period_as_published"]==r["period"] and a["frequency"]==r["frequency"] and Decimal(a["value"])==v
        why=["partner_BOP_not_canonical_customs_valuation","geographic_scope_not_national"]
        if not r["unit_as_published"]:why.append("unit_missing")
        period=r["period"];unit=r["unit_as_published"];metric=meta["series_title"]
    seen.add(key);reasons.update(why)
    verified.append({"period":period,"metric":metric,"unit_as_published":unit,"value":str(v),"raw_record_pointer":r.get("source_rows",r.get("source_row")),"status":"archive_reproduced_not_admitted","blockers":";".join(why)})
out=pathlib.Path("verified-output");out.mkdir()
with (out/"verified.csv").open("w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=["period","metric","unit_as_published","value","raw_record_pointer","status","blockers"]);w.writeheader();w.writerows(verified)
report={**task,"records_reproduced":len(verified),"source_sha256":sha(source),"verified_sha256":sha(out/"verified.csv"),"blocker_counts":dict(reasons),"core_admissions":0,"scope":"Exact archived row reconstruction only. No claim of independently verified original publication."}
(out/"result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n");print(json.dumps(report,ensure_ascii=False))
