"""Offline, fail-closed queue for reviewed monthly additive research packages."""
import csv, hashlib, json, re, sys
from collections import defaultdict
from decimal import Decimal
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/"reports/block0051"
REG=ROOT/"data/admission_queue/registry.json"
CAT=ROOT/"data/catalog.csv"
ALLOWED={"FED_SPEND","FED_REVENUE","OIL_OUTPUT","GAS_OUTPUT","REFINING","CORP_FAILURES","CASH_WITHDRAWALS"}
STATUS="research_estimate_reviewed_additive"
MONTH=re.compile(r"(?:199[1-9]|20[012][0-9])-(?:0[1-9]|1[012])\Z")
DIGEST=re.compile(r"[0-9a-f]{64}\Z")
ID=re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z")

def need(ok,message):
    if not ok:raise ValueError(message)
def load(p):return json.loads(p.read_text(encoding="utf-8"))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def blob(p):
    b=p.read_bytes()
    return hashlib.sha1(f"blob {len(b)}\0".encode()+b).hexdigest()
def read(p,sep=","):
    with p.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f,delimiter=sep)
        return reader.fieldnames,list(reader)
def path(root,s):
    need(isinstance(s,str) and not Path(s).is_absolute(),"relative path required")
    p=(root/s).resolve()
    need(root.resolve() in p.parents and p.is_file() and not (root/s).is_symlink(),"invalid file path "+s)
    return p
def pinned(root,ref):
    need(isinstance(ref,dict) and set(ref)=={"path","sha256"} and DIGEST.fullmatch(ref["sha256"]),"invalid evidence pin")
    p=path(root,ref["path"]);need(sha(p)==ref["sha256"],"hash mismatch "+ref["path"])
    return p
def https(s):
    return isinstance(s,str) and urlsplit(s).scheme=="https" and bool(urlsplit(s).hostname) and not urlsplit(s).username and not urlsplit(s).password
def text(s,n=10):return isinstance(s,str) and len(s.strip())>=n
def value(s):
    need(isinstance(s,str) and re.fullmatch(r"(?:0|[1-9]\d{0,11})(?:\.\d{1,3})?",s),"nonnegative decimal, <=3 fractional digits required")
    return Decimal(s)
def catalog(root):
    _,r=read(root/"data/catalog.csv","|")
    need(len(r)==38 and len({x["code"] for x in r})==38,"catalog identity")
    return {x["code"]:x for x in r}
def facts(root):
    h,r=read(root/"reports/block0051/table1.csv")
    need(len(r)==38 and len(h[10:])==183 and len({x["code"] for x in r})==38,"table identity")
    need(len(set(h))==len(h),"duplicate table column")
    for row in r:
        need(None not in row and None not in row.values(),"table row width")
        need(0 <= int(row["confirmed"]) <= int(row["filled"]) <= int(row["expected"]),"coverage bounds")
    need(sum(int(x["expected"]) for x in r)==6230,"denominator")
    for x in r:need(sum(bool(x[p]) for p in h[10:])==int(x["filled"]),"filled mismatch")
    return h[10:],{x["code"]:x for x in r}
def validate(root,registry,cat):
    need(registry.get("version")==1 and isinstance(registry.get("approved"),list) and len(registry["approved"])<=256,"registry version or size")
    items=[];ids=set();keys=set()
    for ref in registry["approved"]:
        p=pinned(root,ref);j=load(p)
        ident=j.get("id");need(isinstance(ident,str) and ID.fullmatch(ident) and ident not in ids,"package identity");ids.add(ident)
        code=j.get("code");need(code in ALLOWED and code in cat,"unsupported definition; specialized adapter required")
        c=cat[code]
        need(c["frequency"]=="M" and j.get("frequency")=="M" and j.get("aggregation")=="sum","frequency/aggregation")
        need(j.get("meaning")==c["meaning"] and j.get("unit")==c["unit"] and j.get("geography")==c["geography"],"catalog meaning/unit/geography mismatch")
        need(j.get("catalog_sha256")==sha(root/"data/catalog.csv"),"catalog changed; new review required")
        need(j.get("status")==STATUS and j.get("strictly_confirmed") is False,"generic gate cannot grant strict independence")
        review=j.get("review",{})
        need(review.get("decision")=="approved_research_only" and review.get("russian_official_inputs")=="excluded_with_documented_provenance" and review.get("definition_match") is True and review.get("complete_source_periods") is True and review.get("unit_verified") is True,"explicit methodological review required")
        need(text(review.get("reviewer"),3) and text(review.get("method"),30) and text(review.get("limitations"),20),"review record incomplete")
        need(https(j.get("source_url")) and isinstance(j.get("snapshot_date"),str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",j["snapshot_date"]),"source/date")
        ev=j.get("evidence",[]);need(isinstance(ev,list) and 1<=len(ev)<=12,"pinned source evidence required")
        date.fromisoformat(j["snapshot_date"])
        for e in ev:
            need(pinned(root,e).stat().st_size > 0,"empty evidence")
        need(len({e["sha256"] for e in ev}) == len(ev),"duplicate evidence")
        data=pinned(root,j.get("observations"))
        h,rows=read(data);need(h==["period","value","zero_documented"] and 1<=len(rows)<=431,"monthly observations schema/count")
        for r in rows:
            need(None not in r and None not in r.values(),"observation row width")
            m=r["period"];need(MONTH.fullmatch(m) and "1991-01"<=m<="2026-11","month outside calendar")
            v=value(r["value"]);need(r["zero_documented"] in ("true","false") and (v!=0 or r["zero_documented"]=="true"),"undocumented zero")
            if code=="CORP_FAILURES":need(v==v.to_integral_value(),"bankruptcy count not integer")
            k=(code,m);need(k not in keys,"overlapping reviewed packages");keys.add(k)
            items.append({"id":ident,"code":code,"period":m,"value":str(v),"geography":j["geography"],"unit":j["unit"],"source_url":j["source_url"],"snapshot_date":j["snapshot_date"],"status":STATUS,"passport":ref["path"],"passport_sha256":ref["sha256"]})
    return sorted(items,key=lambda r:(r["code"],r["period"]))
def cells(items):
    by=defaultdict(dict)
    for r in items:by[r["code"]][r["period"]]=value(r["value"])
    out={}
    for code,mm in by.items():
        for p,v in mm.items():
            if p>="2022-01":out[(code,p)]=v
        for y in range(1991,2022):
            for q in range(1,5):
                months=[f"{y}-{m:02d}" for m in range(3*q-2,3*q+1)]
                if all(m in mm for m in months):out[(code,f"{y}-Q{q}")]=sum(mm[m] for m in months)
    return out
def archived(root,registry):
    out=[];seen=set()
    for r in registry.get("archive",[]):
        need(r["id"] not in seen,"archive duplicate");seen.add(r["id"])
        p=path(root,r["path"])
        need(blob(p)==r["git_blob"],"archived decision changed: "+r["id"])
        out.append({**r,"cache_verified":True})
    return out
def plan(root=ROOT,registry=None):
    registry=registry if registry is not None else load(root/"data/admission_queue/registry.json")
    cat=catalog(root);grid,f=facts(root);items=validate(root,registry,cat);cc=cells(items)
    new=[];old=[]
    for (c,p),v in sorted(cc.items()):
        r=f[c];need(r["geography"]==cat[c]["geography"] and r["unit"]==cat[c]["unit"],"current row scope differs")
        need(r["status"] in ("no_admitted_observation",STATUS),"existing row requires specialized adapter")
        if r[p]:
            need(Decimal(r[p])==v,"attempt to overwrite admitted observation")
            old.append({"code":c,"period":p})
        else:new.append({"code":c,"period":p,"value":str(v)})
    for code,r in f.items():
        if r["status"]==STATUS:
            for period in grid:
                if r[period]:need((code,period) in cc and cc[(code,period)]==Decimal(r[period]),"reviewed history removed or changed")
    total=sum(int(x["filled"]) for x in f.values())
    priority=[{"code":c,"missing":int(r["expected"])-int(r["filled"]),"ready_cells":sum(x["code"]==c for x in new),"requires_method_review":c not in ALLOWED} for c,r in f.items() if int(r["filled"])<int(r["expected"])]
    priority.sort(key=lambda r:(-r["ready_cells"],-r["missing"],r["code"]))
    return {"input_table_sha256":sha(root/"reports/block0051/table1.csv"),"registry_sha256":sha(root/"data/admission_queue/registry.json"),"filled":total,"expected":6230,"remaining":6230-total,"approved_packages":len(registry["approved"]),"reviewed_monthly_rows":len(items),"ready_cells":new,"already_present":old,"archived_decisions":archived(root,registry),"gap_priority":priority,"status":"ready" if new else "full" if total==6230 else "waiting_for_new_reviewed_evidence","network_requests":0}
def guard(before,after,expected,prior_summary,post_summary):
    oh,old=read(before);nh,new=read(after)
    need(oh==nh,"canonical header changed")
    need(len(old)==len(new)==38,"canonical rows")
    e={(r["code"],r["period"]):Decimal(r["value"]) for r in expected}
    seen=set()
    for a,b in zip(old,new):
        need(all(a[k]==b[k] for k in ("code","indicator","geography","unit","frequency","expected","confirmed")),"changed canonical definition or strict confirmation")
        changed=False
        for p in list(a)[10:]:
            if a[p]==b[p]:continue
            k=(a["code"],p);need(a[p]=="" and k in e and b[p] and Decimal(b[p])==e[k],"unapproved cell change")
            seen.add(k);changed=True
        if changed:need(b["status"]==STATUS,"wrong admission status")
        else:need(a==b,"unplanned row change")
    need(seen==set(e),"missing planned cells")
    need(post_summary["catalog_cells"]==prior_summary["catalog_cells"]+len(e) and post_summary["catalog_expected"]==prior_summary["catalog_expected"]==6230 and post_summary["confirmed_cells"]==prior_summary["confirmed_cells"],"coverage delta")
    return len(seen)
def main():
    cmd=sys.argv[1]
    if cmd=="export":print(json.dumps(validate(ROOT,load(REG),catalog(ROOT)),ensure_ascii=False))
    elif cmd=="plan":print(json.dumps(plan(),ensure_ascii=False,indent=2))
    elif cmd=="guard":
        p=load(Path(sys.argv[2]))
        n=guard(Path(sys.argv[3]),BASE/"table1.csv",p["ready_cells"],load(Path(sys.argv[4])),load(BASE/"summary.json"))
        print(json.dumps({"admitted_cells":n,"strictly_confirmed_added":0}))
    else:raise ValueError("unknown command")
if __name__=="__main__":main()
