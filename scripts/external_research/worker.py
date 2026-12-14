"""Public external data services; all outputs are research candidates, never core admissions."""
import csv,datetime,hashlib,json,math,pathlib,re,sys,time,urllib.request,urllib.parse,urllib.error
def need(ok,m):
    if not ok:raise ValueError(m)
def get(url):
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0 contact via public GitHub repository","Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=50) as r:
        need(urllib.parse.urlsplit(r.url).scheme=="https","HTTPS required")
        b=r.read(12_000_001);need(0<len(b)<=12_000_000,"response cap")
        return json.loads(b),{"url":url,"sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b),"retrieved":datetime.datetime.now(datetime.timezone.utc).isoformat(),"final_host":urllib.parse.urlsplit(r.url).hostname}
def table(path,h,rows):
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(h);w.writerows(rows)
def nasa(task,out):
    points={"south":(45,39),"volga":(51.5,46),"central":(52.5,39),"siberia":(55,73)}
    lat,lon=points[task[5:]]
    q={"parameters":"T2M,PRECTOTCORR","community":"AG","longitude":lon,"latitude":lat,"format":"JSON","start":1991,"end":2025}
    url="https://power.larc.nasa.gov/api/temporal/monthly/point?"+urllib.parse.urlencode(q)
    j,m=get(url);p=j["properties"]["parameter"];need(set(p)=={"T2M","PRECTOTCORR"},"parameter scope")
    rows=[];missing=0
    for k,series in sorted(p.items()):
        for period,v in sorted(series.items()):
            if not re.fullmatch(r"(199[1-9]|20[012][0-9])(0[1-9]|1[0-2])",period):continue
            if v==j.get("header",{}).get("fill_value",-999):missing+=1;continue
            need(isinstance(v,(int,float)) and math.isfinite(v),"invalid number")
            rows.append((task,lat,lon,period[:4]+"-"+period[4:],k,j["parameters"][k]["units"],v))
    need(rows,"empty climate result")
    table(out/"climate.csv",["sample","lat","lon","period","parameter","unit","value"],rows)
    m.update(rows=len(rows),missing=missing,status="research_extract",scope="four illustrative climate grid points; not representative national agricultural or yield statistic")
    return m
def gdelt(out):
    topics={"prices":"Russia (\"food prices\" OR inflation)","business":"Russia (bankruptcy OR layoffs)","budget":"Russia (\"budget deficit\" OR \"tax revenue\")","farming":"Russia (harvest OR drought)"}
    rows=[];seen=set();requests=[];errors=[]
    for i,(topic,query) in enumerate(topics.items()):
        if i:time.sleep(6)
        try:
            url="https://api.gdeltproject.org/api/v2/doc/doc?"+urllib.parse.urlencode({"query":query,"mode":"ArtList","format":"json","maxrecords":50,"timespan":"30d","sort":"DateDesc"})
            j,m=get(url);articles=j["articles"];need(isinstance(articles,list),"article schema");requests.append(m)
            for a in articles:
                u=a["url"];need(urllib.parse.urlsplit(u).scheme in ("http","https"),"article URL")
                key=(topic,u)
                if key in seen:continue
                seen.add(key);rows.append((topic,u,a.get("domain",""),a.get("seendate",""),a.get("language",""),a.get("sourcecountry",""),a.get("title","")))
        except Exception as e:
            errors.append({"topic":topic,"error":str(e)})
            if isinstance(e,urllib.error.HTTPError) and e.code==429:break
    table(out/"article_candidates.csv",["topic","url","domain","seen_date","language","source_country","title"],rows)
    return {"status":"research_extract" if rows else "failed","rows":len(rows),"requests":requests,"errors":errors,"scope":"news discovery index, not independent facts or frequency of economic events"}
def metadata(task,out):
    doi={"retail":"10.17632/n3zjsfdbvr.2","appliances":"10.17632/wt93jy5f2x.2"}[task[5:]]
    j,m=get("https://api.datacite.org/dois/"+doi)
    a=j["data"]["attributes"];need(a["doi"].lower()==doi,"DOI mismatch")
    obj={k:a.get(k) for k in ("doi","titles","publicationYear","version","url","rightsList","relatedIdentifiers","sizes","formats")}
    (out/"dataset_metadata.json").write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n")
    m.update(status="metadata_verified",rows=0,scope="metadata only, not observations; review licence and file sizes before download")
    return m
def main():
    task=sys.argv[1];out=pathlib.Path("external-output")/task;out.mkdir(parents=True,exist_ok=True)
    try:
        if task.startswith("nasa_"):m=nasa(task,out)
        elif task=="gdelt":m=gdelt(out)
        elif task.startswith("meta_"):m=metadata(task,out)
        else:raise ValueError("unknown task")
    except Exception as e:m={"status":"failed","error":repr(e),"rows":0}
    m.update(task=task,core_admissions=0,files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.is_file()})
    (out/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(m,ensure_ascii=False))
    if m["status"]=="failed":sys.exit(1)
if __name__=="__main__":main()
