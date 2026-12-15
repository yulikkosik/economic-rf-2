"""Bounded price qualification and matched-item research; no canonical CPI claims."""
import csv,datetime as dt,hashlib,io,json,math,os,pathlib,re,statistics,sys,tempfile,urllib.request,urllib.error,urllib.parse,zipfile
from collections import defaultdict
from html.parser import HTMLParser

ROOT="https://data.mendeley.com/public-api/zip/n3zjsfdbvr/download/2"
EXPECTED="2263761e8f90740e3e3998fe2d1ddd7273f4b788a737ab0f342ac5d9ef3a364a"
SITES={"food":"https://shopoclick.ru/dannye","fuel":"https://wherefuel.ru/fuel-index"}
def need(c,m):
    if not c:raise ValueError(m)
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def fetch(url,path,cap):
    h=hashlib.sha256();n=0
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0"})
    with urllib.request.urlopen(req,timeout=60) as r,path.open("wb") as f:
        need(urllib.parse.urlsplit(r.url).scheme=="https","HTTPS required")
        final=urllib.parse.urlunsplit(urllib.parse.urlsplit(r.url)._replace(query="",fragment=""))
        while b:=r.read(1024*1024):
            n+=len(b);need(n<=cap,"size cap");h.update(b);f.write(b)
    return {"url":url,"final_url":final,"bytes":n,"sha256":h.hexdigest(),"retrieved_utc":dt.datetime.now(dt.timezone.utc).isoformat()}
def matched(out):
    with tempfile.TemporaryDirectory() as temp:
        p=pathlib.Path(temp)/"source.zip";meta=fetch(ROOT,p,250_000_000)
        need(meta["sha256"]==EXPECTED,"source changed; do not use without review")
        results=[];n=0;conflicts=0;detail=[]
        with zipfile.ZipFile(p) as z:
            files=[f for f in z.infolist() if re.search(r"(?:^|/)data/[^/]+\.csv$",f.filename,re.I)]
            need(files and sum(f.file_size for f in files)<=3_000_000_000,"archive scope")
            for f in files:
                # Collect unique exact-name/date price observations per category. If same
                # name/date has conflicting prices, discard that day, not an arbitrary quote.
                day={}
                with z.open(f) as raw:
                    r=csv.DictReader(io.TextIOWrapper(raw,encoding="utf-8-sig"))
                    need({"name","date","price"}<=set(r.fieldnames or []),"schema")
                    for x in r:
                        name=x["name"].strip();date=x["date"][:10]
                        need(name and re.fullmatch(r"202[1-4]-\d{2}-\d{2}",date),"name/date")
                        v=float(x["price"]);need(math.isfinite(v) and v>0,"price")
                        key=(name,date);n+=1
                        if key not in day:day[key]=v
                        elif day[key]!=v:day[key]=None
                # Monthly mean of log prices with >=3 distinct dated observations.
                monthly=defaultdict(lambda:[0,0.0])
                for (name,date),v in day.items():
                    if v is None:conflicts+=1;continue
                    a=monthly[name,date[:7]];a[0]+=1;a[1]+=math.log(v)
                ratios=defaultdict(list)
                for (name,month),(count,s) in monthly.items():
                    prev=str(int(month[:4])-1)+month[4:]
                    b=monthly.get((name,prev))
                    if count>=3 and b and b[0]>=3:
                        ratios[month].append(s/count-b[1]/b[0])
                category=pathlib.PurePosixPath(f.filename).stem
                for month,rr in sorted(ratios.items()):
                    if len(rr)>=10:
                        results.append({"category":category,"month":month,"matched_exact_names":len(rr),"yoy_pct":round(math.expm1(statistics.mean(rr))*100,6),"status":"retailer_sample_equal_weight_not_national_CPI"})
                detail.append({"category":category,"unique_name_dates":len(day),"eligible_months":sum(len(v)>=10 for v in ratios.values())})
        need(n==8936849,"raw record count mismatch")
        with (out/"matched_category_yoy.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=["category","month","matched_exact_names","yoy_pct","status"]);w.writeheader();w.writerows(results)
        return {**meta,"raw_rows":n,"conflicting_name_dates_excluded":conflicts,"category_months":len(results),"distinct_months":len({r["month"] for r in results}),"categories":detail,"scope":"Benchimol and Palumbo (2024), DOI 10.17632/n3zjsfdbvr.2; exact product name within category, no guaranteed SKU; equal-weight matched monthly geometric price relatives, at least 3 dates in both periods and 10 matches per category. No official Russian weights, no official_data, no claim of national CPI, not a fixed national basket. CC BY-NC-SA 4.0; no raw prices redistributed."}
class Page(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.hidden=0;self.links=[]
    def handle_starttag(self,t,a):
        if t in ("script","style"):self.hidden+=1
        if t=="a":self.links.append(dict(a).get("href",""))
    def handle_endtag(self,t):
        if t in ("script","style"):self.hidden=max(0,self.hidden-1)
    def handle_data(self,s):
        if not self.hidden:self.parts.append(s)
def qualify(task,out):
    p=out/"response.html";m=fetch(SITES[task],p,3_000_000)
    html=p.read_text(encoding="utf-8",errors="replace")
    need("challenge-container" not in html and "captcha" not in html.lower()[:2000],"access challenge")
    q=Page();q.feed(html);s=" ".join(" ".join(q.parts).split())
    need(len(s)>250,"no substantive public text")
    if task=="food":
        terms=["JSON","product_id","price","date","истори","18 город","лиценз","выгруз"]
        analysis={t: t.lower() in s.lower() for t in terms}
        links=[]
        for x in q.links:
            u=urllib.parse.urljoin(m["final_url"],x)
            if urllib.parse.urlsplit(u).scheme=="https" and (".json" in u.lower() or "/api/" in u.lower()) and u not in links:links.append(u)
        decision="review public terms and historical coverage before any download"
    else:
        terms=["АИ-95","Petrol Plus","7 дней","АЗС","Месяц назад"]
        analysis={t:t.lower() in s.lower() for t in terms};links=[]
        decision="seven-day sample; not a complete monthly price"
    # No republishing whole third-party pages. Keep short contextual metadata.
    p.unlink()
    return {**m,"checks":analysis,"public_data_links":links[:20],"decision":decision,"core_admissions":0}
def main():
    task=sys.argv[1];out=pathlib.Path("price-output")/task;out.mkdir(parents=True,exist_ok=False)
    try:r=matched(out) if task=="matched" else qualify(task,out);r["status"]="parsed"
    except urllib.error.HTTPError as e:r={"status":"blocked","reason":"HTTP_"+str(e.code)}
    except (OSError,ValueError,KeyError,AssertionError,zipfile.BadZipFile) as e:r={"status":"blocked","reason":type(e).__name__+":"+str(e)[:200]}
    # A failed source page need not be published.
    p=out/"response.html"
    if p.exists():p.unlink()
    r.update(task=task,core_admissions=0)
    dump(out/"result.json",r);print(json.dumps(r,ensure_ascii=False))
if __name__=="__main__":main()
