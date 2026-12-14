"""Bounded public UN Comtrade valuation test; no paid API, no automatic promotion."""
import csv, json, hashlib, urllib.request, urllib.parse, urllib.error, os, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
BASE="https://comtradeapi.un.org/public/v1/preview/C/M/HS"
PLAN=[(842,202610),(842,202609),(276,202610),(276,202609),(392,202610),(392,202609)]
def need(c,m):
    if not c:raise ValueError(m)
def dump(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def norm(d):
    return {str(k).lower():v for k,v in d.items()}
def finite_decimal(v):
    if v is None or isinstance(v,bool):return None
    try:x=Decimal(str(v))
    except InvalidOperation:return None
    return x if x.is_finite() and x>=0 else None
def test():
    need(finite_decimal(0)==0 and finite_decimal(None) is None and finite_decimal("NaN") is None,"numeric guard")
    need(norm({"fobValue":5})["fobvalue"]==5,"key normalization")
def main():
    test()
    run=os.environ["GITHUB_RUN_ID"];need(run.isdigit(),"run")
    out=Path("data/trade_basis_0124/runs")/(run+"-1");out.mkdir(parents=True,exist_ok=False)
    tasks=[];candidates=[];blocked=False
    for reporter,period in PLAN:
        ident=f"{reporter}_{period}"
        q=urllib.parse.urlencode(dict(reporterCode=reporter,period=period,partnerCode=643,cmdCode="TOTAL",flowCode="M,X",partner2Code=0,customsCode="C00",motCode=0,maxRecords=50))
        url=BASE+"?"+q
        t={"id":ident,"reporter":reporter,"period":period,"url":url,"status":"not_attempted","request_count":0}
        if blocked:tasks.append(t);continue
        t["request_count"]=1
        t["retrieved_utc"]=datetime.now(timezone.utc).isoformat()
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"application/json"})
            with urllib.request.urlopen(req,timeout=30) as r:
                need(urllib.parse.urlsplit(r.url).hostname=="comtradeapi.un.org" and urllib.parse.urlsplit(r.url).scheme=="https","unexpected redirect")
                b=r.read(2_000_001)
            need(0<len(b)<=2_000_000,"size")
            t["raw_sha256"]=hashlib.sha256(b).hexdigest();(out/(ident+".json")).write_bytes(b)
            obj=json.loads(b);need(isinstance(obj,dict) and isinstance(obj.get("data"),list),"not a data response")
            seen=set()
            for r0 in obj["data"]:
                r=norm(r0)
                need(str(r.get("reportercode"))==str(reporter) and str(r.get("partnercode"))=="643" and str(r.get("period"))==str(period) and str(r.get("cmdcode"))=="TOTAL","scope")
                need(str(r.get("partner2code"))=="0" and str(r.get("motcode"))=="0" and str(r.get("customscode"))=="C00","breakdown scope")
                flow=str(r.get("flowcode"));need(flow in ("M","X") and flow not in seen,"flow / duplicate");seen.add(flow)
                field="fobvalue" if flow=="M" else "cifvalue"
                value=finite_decimal(r.get(field))
                # Reporting flags do not identify whether individual valuation fields are estimated.
                # Explicit fields are preserved, but not promoted without the national compilation passport.
                state="explicit_field_present_needs_valuation_provenance" if value is not None else "required_valuation_field_absent"
                candidates.append({"reporter":reporter,"partner":643,"period":period,"partner_flow":flow,"rf_code":"EXPORT" if flow=="M" else "IMPORT","valuation_field":field,"value_usd":"" if value is None else str(value),"value_thousand_usd":"" if value is None else str(value/1000),"primary_value":r.get("primaryvalue"),"is_reported":r.get("isreported"),"is_aggregate":r.get("isaggregate"),"classification":r.get("classificationcode"),"source_url":url,"source_sha256":t["raw_sha256"],"status":state,"core_admitted":False})
            t.update(status="parsed" if seen else "no_data",rows=len(seen))
        except urllib.error.HTTPError as e:
            t.update(status="blocked",reason="HTTP_"+str(e.code))
            blocked=True
        except (OSError,ValueError,TypeError,KeyError) as e:
            t.update(status="blocked",reason=type(e).__name__+":"+str(e)[:180]);blocked=True
        tasks.append(t)
        if not blocked:time.sleep(1)
    dump(out/"tasks.json",tasks);dump(out/"candidates.json",candidates)
    result={"planned_requests":len(PLAN),"actual_requests":sum(t["request_count"] for t in tasks),"task_statuses":dict(Counter(t["status"] for t in tasks)),"candidate_rows":len(candidates),"explicit_valuation_rows":sum(c["value_usd"]!="" for c in candidates),"candidate_statuses":dict(Counter(c["status"] for c in candidates)),"core_admissions":0,"limitations":"Preview test only; explicit FOB/CIF values are not automatically known to be reporter-supplied rather than estimated; country-of-origin/destination and valuation audit remain required. No use of primaryValue as substitute. No retry after failure."}
    dump(out/"summary.json",result);print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__":main()
