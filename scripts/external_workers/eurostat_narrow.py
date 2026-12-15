"""One narrowly scoped Eurostat query; archive candidate bilateral trade, never national totals."""
import csv,datetime as dt,hashlib,itertools,json,math,pathlib,re,sys,urllib.parse,urllib.request,urllib.error
def main(out):
    out.mkdir(parents=True,exist_ok=False)
    filters={"freq":"M","geo":"EU27_2020","partner":"RU","indic_et":"TRD_VAL","sitc06":"TOTAL"}
    query=[("lang","EN"),*filters.items(),("stk_flow","IMP"),("stk_flow","EXP"),("sinceTimePeriod","2002-01")]
    url="https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/ext_st_eu27_2020sitc?"+urllib.parse.urlencode(query)
    meta={"url":url,"scope":"EU27 goods trade with Russia; million EUR, nominal, no seasonal adjustment; reporting bloc only","core_admissions":0,"retrieved_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"methodology":"https://ec.europa.eu/eurostat/cache/metadata/en/ext_go_agg_esms.htm"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"application/json"}),timeout=40) as resp:
            raw=resp.read(1000001)
        if not 0<len(raw)<=1000000:raise ValueError("response size")
        p=json.loads(raw);ids=p["id"];sizes=p["size"];dims=p["dimension"]
        if set(ids)!=set(filters)|{"stk_flow","time"} or len(ids)!=len(sizes):raise ValueError("dimension set")
        codes={}
        for k,n in zip(ids,sizes):
            ix=dims[k]["category"]["index"]
            codes[k]=ix if isinstance(ix,list) else sorted(ix,key=ix.get)
            if len(codes[k])!=n:raise ValueError("dimension count")
        if any(codes[k]!=[v] for k,v in filters.items()) or set(codes["stk_flow"])!={"IMP","EXP"}:raise ValueError("filter mismatch")
        if math.prod(sizes)>1000:raise ValueError("cell cap")
        vals=p["value"];flags=p.get("status",{})
        rows=[]
        for i,combo in enumerate(itertools.product(*(codes[k] for k in ids))):
            r=dict(zip(ids,combo));v=vals.get(str(i))
            if v is None:continue
            if not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or v<0 or not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])",r["time"]):raise ValueError("invalid observation")
            rows.append({"metric":"EU27_"+r["stk_flow"]+"_RU","period":r["time"],"value":v,"unit":"million_EUR","flag":flags.get(str(i),""),"source_url":url,"source_sha256":hashlib.sha256(raw).hexdigest(),"review_status":"candidate_partner_trade"})
        if not rows or len({(r["metric"],r["period"]) for r in rows})!=len(rows):raise ValueError("empty or duplicate series")
        (out/"response.json").write_bytes(raw)
        with (out/"observations.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
        meta.update(status="parsed",rows=len(rows),source_sha256=hashlib.sha256(raw).hexdigest(),publisher_updated=p.get("updated"),first=min(r["period"] for r in rows),last=max(r["period"] for r in rows))
    except urllib.error.HTTPError as e:meta.update(status="blocked",http_status=e.code,rows=0)
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as e:meta.update(status="unresolved",reason=str(e)[:160],rows=0)
    (out/"result.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(meta,ensure_ascii=False))
if __name__=="__main__":main(pathlib.Path(sys.argv[1]))
