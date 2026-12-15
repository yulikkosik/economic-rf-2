"""Build reviewable economic series packets from pinned archive inputs. No automatic core admission."""
import csv,hashlib,json,pathlib,sys,re,calendar
from collections import defaultdict,Counter
from decimal import Decimal
ROOT=pathlib.Path(".")
ONS=ROOT/"data/publisher_wave/runs/49564040607-1"
CROPS={"wheat":"wheat","barley":"barley","corn":"corn","oats":"oats","rye":"rye","sorghum":"sorghum","millet":"millet","rice":"rice, milled"}
SERIES={"erdq":"UK goods exports to Russia, seasonally adjusted","erec":"UK goods imports from Russia, seasonally adjusted","ereo":"UK goods balance with Russia, seasonally adjusted","qdlo":"UK goods exports to Russia, not seasonally adjusted","qdlp":"UK goods imports from Russia, not seasonally adjusted","qdlq":"UK goods balance with Russia, not seasonally adjusted","lgip":"UK goods and services exports to Russia","lgku":"UK goods and services imports from Russia"}
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pin(p):return {"path":str(p),"sha256":sha(p)}
def rows(p):
    with p.open(newline="",encoding="utf-8-sig") as f:return list(csv.DictReader(f))
def write(p,fields,records):
    with p.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(records)
def crop(id,out):
    state=ROOT/"data/dispatcher/incremental_state.json";e=read(state)["tasks"]["source_usda"]
    assert re.fullmatch(r"\d+-\d+",e["run"])
    folder=ROOT/"data/dispatcher/runs"/e["run"]/"source_usda"
    p=folder/"usda_russia.csv";m=folder/"manifest.json";meta=read(m)
    assert meta==e["manifest"] and sha(p)==meta["files"][p.name]
    raw=rows(p);assert len(raw)==meta["rows"]
    grouped=defaultdict(list);excluded=Counter()
    for i,r in enumerate(raw,1):
        if r["Commodity_Description"].strip().lower()!=CROPS[id]:continue
        if r["Attribute_Description"].strip().lower() not in ("production","area harvested"):continue
        y=int(r["Market_Year"]);cy=int(r["Calendar_Year"]);month=int(r["Month"])
        if not 1991<=y<=2026 or not 1<=month<=12 or (cy,month)>(2026,12):
            excluded["outside_requested_period_or_invalid_vintage"]+=1;continue
        v=Decimal(r["Value"]);assert v.is_finite() and v>=0
        key=(r["Commodity_Code"],r["Country_Code"],y,r["Attribute_ID"],r["Unit_ID"])
        grouped[key].append((cy,month,v,i,r))
    result=[];conflicts=[]
    for k,rr in sorted(grouped.items()):
        vintage=max((x[0],x[1]) for x in rr)
        current=[x for x in rr if x[:2]==vintage]
        vals={x[2] for x in current}
        if len(vals)!=1:
            conflicts.append({"key":k,"vintage":vintage,"values":[str(x) for x in sorted(vals)],"source_rows":[x[3] for x in current]});continue
        r=current[0][4]
        result.append({"commodity":r["Commodity_Description"],"attribute":r["Attribute_Description"],"marketing_year":r["Market_Year"],"vintage_year":vintage[0],"vintage_month":vintage[1],"unit_as_published":r["Unit_Description"],"value":str(current[0][2]),"source_rows":";".join(str(x[3]) for x in current),"distinct_vintages":len({x[:2] for x in rr}),"status":"estimate_or_forecast_unresolved"})
    write(out/"observations.csv",["commodity","attribute","marketing_year","vintage_year","vintage_month","unit_as_published","value","source_rows","distinct_vintages","status"],result)
    report={"task":"crop_"+id,"type":"agriculture","records":len(result),"evidence":[pin(p),pin(m)],"source_url":meta["url"],"source_sha256":meta["sha256"],"conflicts":conflicts,"excluded":dict(excluded),"core_admissions":0,"review_required":["USDA calendar/market-year definition and estimate versus actual status","source independence from Russian official inputs","grain after cleaning not proven","harvested area is not sown area"],"classification":"commodity_marketing_year_research_packet"}
    return report
def ons(id,out):
    folder=ONS/("ons_"+id);p=folder/"observations.csv";m=folder/"result.json";meta=read(m)
    assert meta["status"]=="partner_series_extracted" and meta["metadata"]["CDID"].lower()==id
    raw=rows(p);assert len(raw)==meta["observations"]
    data={};result=[]
    for i,r in enumerate(raw,1):
        v=Decimal(r["value"]);assert v.is_finite()
        key=(r["frequency"],r["period_as_published"]);assert key not in data
        data[key]=v
        result.append({"series":id.upper(),"period":key[1],"frequency":key[0],"value":str(v),"unit_as_published":meta["metadata"].get("Unit",""),"source_row":i,"classification":"UK_partner_BOP_auxiliary"})
    checks=[]
    def check(parent,pfreq,children,cfreq):
        k=(pfreq,parent)
        cc=[(cfreq,x) for x in children]
        if k in data and all(x in data for x in cc):
            actual=sum(data[x] for x in cc);expected=data[k]
            checks.append({"period":parent,"parent_frequency":pfreq,"child_frequency":cfreq,"published":str(expected),"sum_children":str(actual),"difference":str(actual-expected),"status":"exact" if actual==expected else "difference_review_required"})
    for y in range(1991,2027):
        check(str(y),"annual",[f"{y} Q{q}" for q in range(1,5)],"quarterly")
        check(str(y),"annual",[f"{y} {calendar.month_abbr[m].upper()}" for m in range(1,13)],"monthly")
        for q in range(1,5):
            check(f"{y} Q{q}","quarterly",[f"{y} {calendar.month_abbr[m].upper()}" for m in range(3*q-2,3*q+1)],"monthly")
    write(out/"observations.csv",["series","period","frequency","value","unit_as_published","source_row","classification"],result)
    write(out/"reconciliation.csv",["period","parent_frequency","child_frequency","published","sum_children","difference","status"],checks)
    return {"task":"ons_"+id,"type":"partner_trade","records":len(result),"evidence":[pin(p),pin(m)],"source_url":meta["task"]["url"],"source_sha256":meta["source_sha256"],"series_title":meta["metadata"]["Title"],"scope":SERIES[id],"frequency_counts":dict(Counter(r["frequency"] for r in result)),"unit_verified":bool(meta["metadata"].get("Unit")),"reconciliations":len(checks),"exact_reconciliations":sum(c["status"]=="exact" for c in checks),"nonexact_reconciliations":sum(c["status"]!="exact" for c in checks),"core_admissions":0,"review_required":["explicit published currency and scale","balance-of-payments not interchangeable with customs FOB/CIF","separate adjustment, services and frequencies","no national Russian totals"],"classification":"partner_trade_research_packet"}
if __name__=="__main__":
    kind,id=sys.argv[1].split("_",1);out=pathlib.Path("packet-output");out.mkdir()
    report=crop(id,out) if kind=="crop" else ons(id,out)
    report["observations_sha256"]=sha(out/"observations.csv")
    (out/"passport.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(report,ensure_ascii=False))
