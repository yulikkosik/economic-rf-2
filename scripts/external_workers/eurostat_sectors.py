"""Bounded Eurostat product-group acquisition; no national totals or double counting."""
import csv,datetime as dt,hashlib,itertools,json,decimal,pathlib,re,sys,urllib.parse,urllib.request,urllib.error
D=decimal.Decimal
def need(ok,msg):
    if not ok:raise ValueError(msg)
def main(out):
    out.mkdir(parents=True,exist_ok=False)
    filters={"freq":"M","geo":"EU27_2020","partner":"RU","indic_et":"TRD_VAL"}
    query=[("lang","EN"),*filters.items(),("stk_flow","IMP"),("stk_flow","EXP"),("sinceTimePeriod","2022-01")]
    url="https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/ext_st_eu27_2020sitc?"+urllib.parse.urlencode(query)
    meta={"url":url,"retrieved_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"core_admissions":0,"scope":"EU27 reporter-side trade with Russia, product groups; overlapping aggregates retained separately, never summed indiscriminately"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"application/json"}),timeout=40) as res:
            raw=res.read(2000001)
        need(0<len(raw)<=2000000,"response cap")
        p=json.loads(raw,parse_float=D);ids=p["id"];dims=p["dimension"]
        need(set(ids)==set(filters)|{"stk_flow","sitc06","time"},"dimensions")
        codes={}
        for k,n in zip(ids,p["size"]):
            ix=dims[k]["category"]["index"]
            codes[k]=sorted(ix,key=ix.get) if isinstance(ix,dict) else ix
            need(len(codes[k])==n,"dimension cardinality")
        need(all(codes[k]==[v] for k,v in filters.items()) and set(codes["stk_flow"])=={"IMP","EXP"},"scope")
        need(dims["indic_et"]["category"]["label"]["TRD_VAL"]=="Trade value in million ECU/EURO","unit")
        need(len(codes["sitc06"])<=40 and len(codes["time"])<=72,"scope cap")
        digest=hashlib.sha256(raw).hexdigest()
        labels=dims["sitc06"]["category"]["label"]
        rows=[]
        for i,combo in enumerate(itertools.product(*(codes[k] for k in ids))):
            r=dict(zip(ids,combo));v=p["value"].get(str(i))
            if v is None or r["sitc06"]=="TOTAL":continue
            v=D(v)
            need(v.is_finite() and v>=0 and re.fullmatch(r"202[2-6]-(0[1-9]|1[0-2])",r["time"]),"value or period")
            c=r["sitc06"]
            rows.append({"metric":"EU27_"+r["stk_flow"]+"_RU_"+c,"product_code":c,"product_label":labels[c],"period":r["time"],"value":str(v),"unit":"million_EUR","flag":p.get("status",{}).get(str(i),""),"source_url":url,"source_sha256":digest,"review_status":"candidate_partner_trade_no_cross_group_sum"})
        need(rows and len({(r["metric"],r["period"]) for r in rows})==len(rows),"empty or duplicate")
        (out/"response.json").write_bytes(raw)
        with (out/"observations.csv").open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
        meta.update(status="parsed",rows=len(rows),groups={k:labels[k] for k in codes["sitc06"] if k!="TOTAL"},source_sha256=digest,publisher_updated=p.get("updated"),first=min(r["period"] for r in rows),last=max(r["period"] for r in rows))
    except urllib.error.HTTPError as e:meta.update(status="blocked",http_status=e.code,rows=0)
    except (ValueError,OSError,KeyError,TypeError,decimal.InvalidOperation) as e:meta.update(status="unresolved",reason=str(e)[:160],rows=0)
    (out/"result.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(meta,ensure_ascii=False))
if __name__=="__main__":main(pathlib.Path(sys.argv[1]))
