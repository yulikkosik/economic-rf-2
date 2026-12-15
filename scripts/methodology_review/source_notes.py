"""Reproduce manual source review against archived ONS data. No new admission."""
import csv,json,pathlib,hashlib
from decimal import Decimal
R=pathlib.Path(".")
p=R/"data/methodology_review/source_notes/ons_usda_20261215.json"
j=json.loads(p.read_text());results=[]
for s in j["ons"]:
    a=R/"data/publisher_wave/runs/49564040607-1"/("ons_"+s["id"])/"observations.csv"
    with a.open(newline="") as f:
        rows={r["period_as_published"]:Decimal(r["value"]) for r in csv.DictReader(f) if r["frequency"]=="annual"}
    diffs=[year for year,v in s["annual"].items() if rows.get(year)!=Decimal(v)]
    results.append({"series":s["id"],"checked_annual_rows":len(s["annual"]),"differences":diffs,"archive_sha256":hashlib.sha256(a.read_bytes()).hexdigest(),"unit_scope":s["unit_interpretation"]})
assert all(not r["differences"] for r in results)
print(json.dumps({"results":results,"core_admissions":0,"usda_provenance_scope":j["usda"]["scope"]},ensure_ascii=False))
