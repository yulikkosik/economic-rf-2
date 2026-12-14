"""Independent price research; outputs separate from national core."""
import csv,datetime as dt,hashlib,io,json,math,os,pathlib,re,statistics,sys,tempfile,urllib.request,zipfile,html
from collections import defaultdict
URLS={
"retail":"https://data.mendeley.com/public-api/zip/n3zjsfdbvr/download/2",
"appliances":"https://data.mendeley.com/public-api/zip/wt93jy5f2x/download/2"}
FUEL=[
"rost-prodolzhaetsya-roznichnye-ceny-azs-rossii-19-maya-2025",
"bystryj-rost-roznichnye-ceny-azs-rossii-17-avgusta-2026",
"slaboe-snizhenie-roznichnye-ceny-azs-rossii-4-maya-2026",
"bystryj-rost-roznichnye-ceny-azs-rossii-31-avgusta-2026",
"roznichnye-ceny-azs-rossii-mart-2026",
"stabilnyj-rost-roznichnye-ceny-azs-rossii-yanvar-2026",
"povsemestnyj-rost-roznichnye-ceny-azs-rossii-22-iyunya-2026",
"povyshenie-cen-roznichnye-ceny-azs-rossii-9-sentyabrya",
"povyshenie-cen-roznichnye-ceny-azs-rossii-16-sentyabrya",
"nebolshoj-rost-roznichnye-ceny-azs-rossii-9-dekabrya",
"slaboe-kolebanie-roznichnye-ceny-azs-rossii-9-iyunya-2025"]
def need(ok,msg):
    if not ok:raise ValueError(msg)
def download(url,dest,cap):
    h=hashlib.sha256();n=0
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0"}),timeout=60) as r:
        need(r.url.startswith("https://"),"HTTPS")
        with dest.open("wb") as f:
            while b:=r.read(1024*1024):
                n+=len(b);need(n<=cap,"size cap");h.update(b);f.write(b)
    return {"url":url,"bytes":n,"sha256":h.hexdigest(),"retrieved":dt.datetime.now(dt.timezone.utc).isoformat()}
def write(path,header,rows):
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(header);w.writerows(rows)
def number(v):
    try:
        v=float(v);return v if math.isfinite(v) and v>0 else None
    except (ValueError,TypeError):return None
def appliance(z,out):
    files=[i for i in z.infolist() if re.search(r"(?:^|/)prices/[^/]+\.csv$",i.filename,re.I)]
    need(len(files)==30,"expected 30 product files")
    result=[];count=0
    for f in files:
        with z.open(f) as raw:
            r=csv.reader(io.TextIOWrapper(raw,encoding="utf-8-sig"),delimiter=";")
            header=next(r);need(len(header)>1,"price columns")
            groups=defaultdict(list)
            for row in r:
                if not row:continue
                need(len(row)==len(header),"width")
                m=re.match(r"(\d{1,2})/(\d{1,2})/(\d{2,4})",row[0].strip())
                need(m is not None,"date")
                a,b,y=map(int,m.groups());y+=2000 if y<100 else 0
                # Source description specifies July–October 2015; dates are day/month/year.
                d=dt.date(y,b,a);need(d.year==2015 and 7<=d.month<=10,"date outside scope")
                vals=[v for x in row[1:] if (v:=number(x.strip())) is not None]
                groups[d.strftime("%Y-%m")].extend(vals);count+=len(vals)
            for p,vals in sorted(groups.items()):
                if vals:result.append((pathlib.PurePosixPath(f.filename).stem,p,len(vals),round(statistics.median(vals),4)))
    write(out/"appliance_monthly.csv",["product_id","month","valid_listings","median_posted_price"],result)
    return {"observations":count,"derived_rows":len(result),"products":len(files),"scope":"posted listings, not transactions, 30 selected appliances; CC BY 4.0; Bazenkov, Sandomirskaia, Kuznetsova (2019), DOI 10.17632/wt93jy5f2x.2"}
def retail(z,out):
    files=[i for i in z.infolist() if re.search(r"(?:^|/)data/[^/]+\.csv$",i.filename,re.I)]
    need(files,"no independent data folder CSVs")
    result=[];count=0;skipped=[];invalid=0
    for f in files:
        need(f.file_size<=900_000_000,"file cap")
        with z.open(f) as raw:
            r=csv.DictReader(io.TextIOWrapper(raw,encoding="utf-8-sig"))
            if not {"name","date","price"}.issubset(r.fieldnames or []):
                skipped.append({"file":f.filename,"columns":r.fieldnames});continue
            weekly=defaultdict(lambda:[0,0.0])
            for row in r:
                v=number(row["price"])
                if v is None:invalid+=1;continue
                d=dt.date.fromisoformat(row["date"][:10]);need(2021<=d.year<=2024,"unexpected observation date")
                p=d.isoformat();weekly[p][0]+=1;weekly[p][1]+=math.log(v);count+=1
            for p,(n,s) in sorted(weekly.items()):
                result.append((pathlib.PurePosixPath(f.filename).stem,p,n,round(math.exp(s/n),6)))
    need(count>0,"no independent price observations")
    write(out/"retail_weekly_research.csv",["category","week","valid_price_rows","geometric_mean_posted_price"],result)
    return {"observations":count,"derived_rows":len(result),"files":len(files),"skipped":skipped,"invalid_prices":invalid,"scope":"One retailer, changing assortment, geometric mean levels NOT matched-price CPI. Only data/ CSVs; official_data and rosstat_procedure excluded. Noncommercial share-alike CC BY-NC-SA 4.0; Benchimol and Palumbo (2024), DOI 10.17632/n3zjsfdbvr.2"}
def fuel(task,out):
    slug=FUEL[int(task.split("_")[1])]
    url="https://www.omt-consult.ru/news/post/"+slug
    with tempfile.TemporaryDirectory() as t:
        p=pathlib.Path(t)/"page";m=download(url,p,5_000_000)
        txt=html.unescape(re.sub(r"<[^>]*>"," ",p.read_text(encoding="utf-8",errors="replace")))
        txt=re.sub(r"\s+"," ",txt)
        need("BenzUp" in txt,"source attribution absent")
        period=re.search(r"В период с\s+(\d{2}\.\d{2}\.\d{4})\s+по\s+(\d{2}\.\d{2}\.\d{4})\s+на АЗС по всей России",txt,re.I)
        need(period,"national date range not explicit")
        start,end=[dt.datetime.strptime(x,"%d.%m.%Y").date().isoformat() for x in period.groups()]
        fragment=txt[period.end():period.end()+1500].split("Наибольшее")[0]
        rows=[]
        for k in ("АИ-98/100","АИ-95","АИ-92","ДТ","СУГ","КПГ"):
            v=re.search(re.escape(k)+r"\s+[^;]{0,90}?\s+до\s+(\d+[,.]\d+)\s*руб\./л",fragment,re.I)
            if v:rows.append((start,end,k,float(v[1].replace(",",".")),url,m["sha256"]))
        need(any(r[2]=="АИ-95" for r in rows),"AI95 national price not explicit")
        write(out/"fuel.csv",["interval_start","interval_end","grade","rub_per_litre","source","page_sha256"],rows)
        return {**m,"observations":len(rows),"scope":"BenzUp/OMT estimates; national end-of-period quote, not complete monthly mean; no official Russian figures used"}
def main():
    task=sys.argv[1];out=pathlib.Path("price-output")/task;out.mkdir(parents=True,exist_ok=True)
    try:
        if task in URLS:
            with tempfile.TemporaryDirectory() as t:
                p=pathlib.Path(t)/"data.zip";m=download(URLS[task],p,250_000_000)
                with zipfile.ZipFile(p) as z:
                    need(sum(i.file_size for i in z.infolist())<=3_000_000_000,"archive expanded cap")
                    m.update(appliance(z,out) if task=="appliances" else retail(z,out))
        else:m=fuel(task,out)
        m["status"]="success"
    except Exception as e:m={"status":"failed","error":repr(e)}
    m.update(task=task,core_admissions=0,files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.is_file()})
    (out/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(m,ensure_ascii=False))
    if m["status"]=="failed":sys.exit(1)
if __name__=="__main__":main()
