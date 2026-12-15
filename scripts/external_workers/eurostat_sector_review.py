"""Offline sector audit against preserved source JSON and independently queried totals.
Independent queries share the same publisher; this is consistency, not independent-source corroboration."""
import csv,decimal,hashlib,itertools,json,pathlib,sys
D=decimal.Decimal
BASE=pathlib.Path("data/external_workers")
def need(ok,msg):
    if not ok:raise ValueError(msg)
def read_source(folder):
    m=json.loads((folder/"result.json").read_text())
    raw=(folder/"response.json").read_bytes()
    need(m["status"]=="parsed" and m["core_admissions"]==0 and hashlib.sha256(raw).hexdigest()==m["source_sha256"],"source integrity")
    p=json.loads(raw,parse_float=D);ids=p["id"];dims=p["dimension"];codes={}
    for k,n in zip(ids,p["size"]):
        ix=dims[k]["category"]["index"]
        codes[k]=sorted(ix,key=ix.get) if isinstance(ix,dict) else ix
        need(len(codes[k])==n,"dimension size")
    need(set(ids)=={"freq","stk_flow","indic_et","partner","sitc06","geo","time"},"dimension set")
    need(all(codes[k]==[v] for k,v in {"freq":"M","indic_et":"TRD_VAL","partner":"RU","geo":"EU27_2020"}.items()),"scope")
    need(set(codes["stk_flow"])=={"IMP","EXP"} and dims["indic_et"]["category"]["label"]["TRD_VAL"]=="Trade value in million ECU/EURO","unit/flow")
    data={}
    for i,combo in enumerate(itertools.product(*(codes[k] for k in ids))):
        if str(i) not in p["value"]:continue
        r=dict(zip(ids,combo));v=D(p["value"][str(i)])
        need(v.is_finite() and v>=0,"value")
        data[(r["stk_flow"],r["sitc06"],r["time"])]=(v,p.get("status",{}).get(str(i),""))
    return m,p,data
def audit(sector,total):
    m,p,d=read_source(sector);tm,tp,td=read_source(total)
    need(m["publisher_updated"]==tm["publisher_updated"],"publisher vintage mismatch")
    labels=p["dimension"]["sitc06"]["category"]["label"]
    expected={(f,g,t):(v,flag) for (f,g,t),(v,flag) in d.items() if g!="TOTAL"}
    with (sector/"observations.csv").open(newline="",encoding="utf-8") as f:rows=list(csv.DictReader(f))
    seen=set()
    for r in rows:
        flow=r["metric"].split("_")[1];k=(flow,r["product_code"],r["period"])
        need(k in expected and k not in seen,"unexpected or duplicate row")
        need((D(r["value"]),r["flag"])==expected[k] and r["product_label"]==labels[k[1]],"CSV value or label mismatch")
        need(r["source_sha256"]==m["source_sha256"] and r["source_url"]==m["url"] and r["unit"]=="million_EUR","CSV provenance")
        seen.add(k)
    need(seen==set(expected) and len(rows)==m["rows"],"incomplete reproduction")
    checks=[]
    for (f,g,t),(v,flag) in sorted(d.items()):
        if g!="TOTAL":continue
        need((f,g,t) in td and td[(f,g,t)][0]==v,"separate total query mismatch")
        parts=[d[(f,"SITC"+str(i),t)][0] for i in range(10)]
        delta=sum(parts)-v
        need(abs(delta)<=D("0.55"),"section sum exceeds rounding bound")
        checks.append({"flow":f,"period":t,"total":str(v),"section_sum":str(sum(parts)),"difference":str(delta)})
    need(bool(checks),"missing totals")
    return {"source_sha256":m["source_sha256"],"total_source_sha256":tm["source_sha256"],"source_rows":len(rows),"groups":len(labels)-1,"exact_total_query_matches":len(checks),"section_checks":len(checks),"max_section_difference_million_EUR":str(max(abs(D(x["difference"])) for x in checks)),"rounding_tolerance_million_EUR":"0.55","core_admissions":0,"scope":"Publisher-internal consistency only; sections 0-9 summed, overlapping groups never added; partner trade not national Russia totals"},checks
def main(out):
    out.mkdir(parents=True,exist_ok=False)
    summary,checks=audit(BASE/"eurostat_sectors/runs/49631433308",BASE/"eurostat/runs/49624088801")
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    with (out/"checks.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(checks[0]));w.writeheader();w.writerows(checks)
    print(json.dumps(summary))
if __name__=="__main__":main(pathlib.Path(sys.argv[1]))
