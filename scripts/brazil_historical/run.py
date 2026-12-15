"""Acquire historical Brazilian customs records from publisher-linked CSVs; no imputation."""
import csv,hashlib,io,json,pathlib,re,sys,urllib.request,urllib.parse,unicodedata
from html.parser import HTMLParser
from collections import defaultdict
from decimal import Decimal
URL="https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/base-de-dados-bruta"
HOSTS={"www.gov.br","balanca.economia.gov.br","balanca.mdic.gov.br","balanca.comexstat.mdic.gov.br","www.mdic.gov.br","mdic.gov.br"}
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urllib.parse.urlsplit(newurl)
        if u.scheme!="https" or u.hostname not in HOSTS:raise ValueError("unapproved redirect "+str(u.hostname))
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def get(url,cap):
    u=urllib.parse.urlsplit(url)
    if u.scheme!="https" or u.hostname not in HOSTS:raise ValueError("unapproved source "+url)
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicEvidenceResearch/1.0"})
    with urllib.request.build_opener(Redirect()).open(req,timeout=90) as r:
        raw=r.read(cap+1)
        if len(raw)>cap or not raw:raise ValueError("source size cap")
        return raw,r.geturl()
def sha(b):return hashlib.sha256(b).hexdigest()
class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="a" and a.get("href"):self.links.append(urllib.parse.urljoin(URL,a["href"]))
def norm(s):
    return "".join(x for x in unicodedata.normalize("NFKD",s.lower()) if not unicodedata.combining(x))
def discover():
    raw,final=get(URL,4_000_000);p=Links();p.feed(raw.decode("utf-8"))
    links=sorted(set(p.links));out={}
    for year in range(1991,1997):
        match=[u for u in links if re.search(r"(?:^|/)imp[_-]?"+str(year)+r"\.csv(?:\?|$)",u,re.I) and urllib.parse.urlsplit(u).hostname in HOSTS]
        if len(match)==1:out[str(year)]=match[0]
    country=[u for u in links if re.search(r"/pais\.csv(?:\?|$)",u,re.I) and urllib.parse.urlsplit(u).hostname in HOSTS]
    if len(country)!=1:raise ValueError("country dictionary unavailable")
    raw_c,final_c=get(country[0],2_000_000)
    rows=list(csv.DictReader(io.StringIO(raw_c.decode("latin1")),delimiter=";"))
    labels=[r for r in rows if r.get("CO_PAIS","").strip()=="676"]
    if len(labels)!=1 or not any("russia" in norm(v) for v in labels[0].values() if isinstance(v,str)):raise ValueError("country code not verified")
    return {"publisher_page":final,"publisher_sha256":sha(raw),"country_url":final_c,"country_sha256":sha(raw_c),"country_record":labels[0],"links":out}
def extract(year,plan,out):
    url=plan["links"].get(str(year))
    result={"year":year,"status":"blocked","core_admissions":0,"publisher":plan["publisher_page"],"country_code":676}
    if not url:result["reason"]="publisher link missing"
    else:
        try:
            raw,final=get(url,350_000_000);result.update(url=final,sha256=sha(raw),bytes=len(raw))
            reader=csv.DictReader(io.TextIOWrapper(io.BytesIO(raw),encoding="latin1",newline=""),delimiter=";")
            required={"CO_ANO","CO_MES","CO_NBM","CO_PAIS","SG_UF","KG_LIQUIDO","VL_FOB"}
            if not required.issubset(reader.fieldnames or []):raise ValueError("historical NBM schema missing")
            totals=defaultdict(int);counts=defaultdict(int);allmonths=set();count=0
            for r in reader:
                count+=1
                y,m=int(r["CO_ANO"]),int(r["CO_MES"])
                if y!=year or not 1<=m<=12:raise ValueError("year/month mismatch")
                allmonths.add(m)
                if r["CO_PAIS"].strip()!="676":continue
                v=Decimal(r["VL_FOB"])
                if not v.is_finite() or v<0 or v!=v.to_integral_value():raise ValueError("FOB value invalid")
                totals[m]+=int(v);counts[m]+=1
            if count==0:raise ValueError("empty archive")
            with (out/"monthly.csv").open("w",newline="") as f:
                w=csv.writer(f);w.writerow(["period","reporter","origin","flow","valuation","value_usd","source_sha256","matched_source_rows"])
                for m,v in sorted(totals.items()):w.writerow([f"{year}-{m:02d}","Brazil","Russia","import","FOB",v,result["sha256"],counts[m]])
            quarters={}
            # 1991 territorial transition requires separate review; do not merge Soviet Union.
            if year>=1992:
                for q in range(1,5):
                    mm=range(3*q-2,3*q+1)
                    if all(m in totals for m in mm):quarters[f"{year}-Q{q}"]=str(Decimal(sum(totals[m] for m in mm))/1000)
            result.update(status="parsed_review_required",source_rows=count,all_months=sorted(allmonths),russian_months=len(totals),quarter_candidates=quarters,scope="Brazil import FOB mirror, Russian origin code 676 only; missing months not zero; 1991 excluded from quarter candidates pending territorial review")
        except (OSError,ValueError,KeyError,ArithmeticError) as e:result["reason"]=str(e)[:500]
    (out/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n");print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__":
    if sys.argv[1]=="discover":
        print(json.dumps(discover(),ensure_ascii=False,separators=(",",":")))
    else:
        out=pathlib.Path("historical-output");out.mkdir()
        extract(int(sys.argv[1]),json.loads(sys.argv[2]),out)
