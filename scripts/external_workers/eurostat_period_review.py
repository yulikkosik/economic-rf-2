"""Reproduce Eurostat observations from archived publisher JSON and align project periods.
Derived quarterly sums are candidate partner series, not Russian national totals."""
import csv,decimal,hashlib,itertools,json,pathlib,sys
D=decimal.Decimal
ROOT=pathlib.Path("data/external_workers/eurostat/runs")
def sha(b):return hashlib.sha256(b).hexdigest()
def check(ok,msg):
    if not ok:raise ValueError(msg)
def audit(folder):
    m=json.loads((folder/"result.json").read_text())
    raw=(folder/"response.json").read_bytes()
    check(m["status"]=="parsed" and m["core_admissions"]==0 and sha(raw)==m["source_sha256"],"source hash")
    p=json.loads(raw,parse_float=D)
    ids=p["id"];dims=p["dimension"]
    check(ids==["freq","stk_flow","indic_et","partner","sitc06","geo","time"],"dimensions")
    fixed={"freq":"M","indic_et":"TRD_VAL","partner":"RU","sitc06":"TOTAL","geo":"EU27_2020"}
    codes={}
    for k,n in zip(ids,p["size"]):
        ix=dims[k]["category"]["index"]
        codes[k]=sorted(ix,key=ix.get) if isinstance(ix,dict) else ix
        check(len(codes[k])==n,"dimension cardinality")
    check(all(codes[k]==[v] for k,v in fixed.items()),"scope")
    check(set(codes["stk_flow"])=={"IMP","EXP"},"flows")
    check(dims["indic_et"]["category"]["label"]["TRD_VAL"]=="Trade value in million ECU/EURO","publisher unit")
    expected={}
    for i,c in enumerate(itertools.product(*(codes[k] for k in ids))):
        if str(i) not in p["value"]:continue
        x=dict(zip(ids,c));v=D(p["value"][str(i)])
        check(v.is_finite() and v>=0,"value")
        expected[("EU27_"+x["stk_flow"]+"_RU",x["time"])]=(v,p.get("status",{}).get(str(i),""))
    with (folder/"observations.csv").open(newline="",encoding="utf-8") as f:rows=list(csv.DictReader(f))
    check(len(rows)==len(expected)==m["rows"],"row count")
    found={}
    for r in rows:
        k=(r["metric"],r["period"])
        check(k not in found and k in expected,"duplicate or unknown observation")
        check((D(r["value"]),r["flag"])==expected[k],"CSV reproduction mismatch")
        check(r["unit"]=="million_EUR" and r["source_sha256"]==m["source_sha256"] and r["source_url"]==m["url"],"provenance")
        found[k]=r
    check(found.keys()==expected.keys(),"complete reproduction")
    out=[];missing=[]
    for metric in sorted({k[0] for k in found}):
        for year in range(2002,2022):
            for q in range(1,5):
                months=[f"{year}-{i:02d}" for i in range(q*3-2,q*3+1)]
                src=[found.get((metric,t)) for t in months]
                if any(r is None for r in src):
                    missing.append((metric,f"{year}-Q{q}"));continue
                out.append({"metric":metric,"period":f"{year}-Q{q}","frequency":"Q","value":str(sum(D(r["value"]) for r in src)),"unit":"million_EUR","derivation":"sum_three_publisher_months","source_periods":";".join(months),"flags":";".join(r["flag"] for r in src),"source_sha256":m["source_sha256"],"source_url":m["url"],"status":"candidate_partner_trade_not_national_total"})
        for k,r in sorted(found.items()):
            if k[0]!=metric or int(k[1][:4])<2022:continue
            out.append({"metric":metric,"period":k[1],"frequency":"M","value":r["value"],"unit":"million_EUR","derivation":"publisher_month","source_periods":k[1],"flags":r["flag"],"source_sha256":m["source_sha256"],"source_url":m["url"],"status":"candidate_partner_trade_not_national_total"})
    return out,{"archive":str(folder),"source_sha256":m["source_sha256"],"source_rows":len(rows),"quarterly_rows":sum(r["frequency"]=="Q" for r in out),"monthly_rows":sum(r["frequency"]=="M" for r in out),"missing_quarters":missing,"publisher_update":m["publisher_updated"],"core_admissions":0}
def main(out):
    out.mkdir(parents=True,exist_ok=False)
    summaries=[]
    for folder in sorted(ROOT.glob("*")):
        if not (folder/"response.json").is_file():continue
        rows,s=audit(folder)
        target=out/folder.name;target.mkdir()
        with (target/"project_periods.csv").open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
        summaries.append(s)
    check(bool(summaries),"no source")
    result={"sources":summaries,"core_admissions":0,"scope":"EU27 fixed composition reporting-side bilateral trade, not global Russia import/export; EUR, not USD"}
    (out/"summary.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))
if __name__=="__main__":main(pathlib.Path(sys.argv[1]))
