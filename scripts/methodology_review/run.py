"""Per-indicator gap and requirement packets. Never grant admission."""
import csv,json,hashlib,pathlib,sys
from decimal import Decimal
R=pathlib.Path(".")
def rows(p,delimiter=","):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f,delimiter=delimiter))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
code=sys.argv[1]
catalog=R/"data/catalog.csv";table=R/"reports/block0051/table1.csv"
c=next(x for x in rows(catalog,"|") if x["code"]==code)
r=next(x for x in rows(table) if x["code"]==code)
assert int(r["filled"])==sum(bool(v) for k,v in r.items() if len(k)==7 and k[:4].isdigit())
# Source evidence constraints are taken from the catalog, not invented as approvals.
periods=[k for k in r if len(k)==7 and k[:4].isdigit()]
missing=[p for p in periods if not r[p]]
if c["frequency"]=="Y":missing=[p for p in missing if p.endswith("-Q4") or p.endswith("-12")]
if c["frequency"]=="Q":missing=[p for p in missing if "-Q" in p or p[-2:] in ("03","06","09","12")]
assert int(r["filled"])<=int(r["expected"])
result={"code":code,"category":c["category"],"definition":c["meaning"],"unit":c["unit"],"frequency":c["frequency"],"geography":c["geography"],"required_source_checks":c["checks"],"suggested_sources":c["sources"],"expected":int(r["expected"]),"filled":int(r["filled"]),"missing_count":int(r["expected"])-int(r["filled"]),"unfilled_calendar_columns":missing,"calendar_note":"Calendar columns are a screening list; canonical expected count is authoritative.","catalog_sha256":digest(catalog),"table_sha256":digest(table),"core_admissions":0,"status":"requirements_profile_not_methodological_approval"}
out=pathlib.Path("review-output");out.mkdir();(out/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
print(json.dumps({k:result[k] for k in ("code","expected","filled","missing_count","status")}))
