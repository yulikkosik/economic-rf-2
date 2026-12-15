"""Four independent source qualification jobs; no promotion without review."""
import csv,hashlib,json,re,sys,urllib.request,urllib.error,urllib.parse
from html.parser import HTMLParser
from pathlib import Path
from datetime import datetime,timezone
from decimal import Decimal

SOURCES={
"fuel":[("fuel_index","https://benzinanet.com/dinamika/")],
"sanctions":[("ofac_archive","https://ofac.treasury.gov/specially-designated-nationals-list-sdn-list/archive-of-changes-to-the-sdn-list")],
"crop":[("crop2021","https://glam1.gsfc.nasa.gov/api/doc/cropmask/v1/GDA-CropID-Russia_2021_WinterGrains"),("crop2022","https://glam1.gsfc.nasa.gov/api/doc/cropmask/v1/GDA-CropID-Russia_2022_Rice")],
"bankruptcy":[("court_corpus","https://sudfact.ru/stat/god/bankruptcy-legal/2026")]}
CODES={"fuel":"PETROL_PRICE","sanctions":"SANCTION_ACTIVE","crop":"CROP_AREA","bankruptcy":"CORP_FAILURES"}
class Parse(HTMLParser):
    def __init__(self):
        super().__init__();self.parts=[];self.rows=[];self.row=None;self.cell=None;self.links=[];self.link=None;self.hidden=0
    def handle_starttag(self,t,a):
        if t in ("script","style"):self.hidden+=1
        if t=="tr":self.row=[]
        if t in ("td","th") and self.row is not None:self.cell=[]
        if t=="a":self.link=[dict(a).get("href",""),[]]
    def handle_data(self,d):
        if self.hidden:return
        self.parts.append(d)
        if self.cell is not None:self.cell.append(d)
        if self.link is not None:self.link[1].append(d)
    def handle_endtag(self,t):
        if t in ("script","style"):self.hidden=max(0,self.hidden-1)
        if t in ("td","th") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()));self.cell=None
        if t=="tr" and self.row is not None:
            self.rows.append(self.row);self.row=None;self.cell=None
        if t=="a" and self.link is not None:
            self.links.append((self.link[0]," ".join("".join(self.link[1]).split())));self.link=None
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def fetch(url):
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"text/html"})
    with urllib.request.urlopen(req,timeout=35) as r:
        assert urllib.parse.urlsplit(r.url).scheme=="https"
        raw=r.read(2_000_001);assert 0<len(raw)<=2_000_000,"response size"
        p=Parse();p.feed(raw.decode("utf-8",errors="replace"))
        return p,{"url":url,"final_url":r.url,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"retrieved":datetime.now(timezone.utc).isoformat(),"http_status":r.status}
def fuel(p):
    out=[];col=None
    for r in p.rows:
        labels=[x.upper().replace(" ","").replace("‑","-").replace("–","-") for x in r]
        if "АИ-95" in labels:
            col=labels.index("АИ-95");continue
        if col is None or len(r)<=col:continue
        d=r[0];v=r[col].replace(",",".").replace(" ","")
        if re.fullmatch(r"\d{1,2}\.\d{2}(?:\.\d{4})?|\d{4}-\d{2}-\d{2}",d) and re.fullmatch(r"\d+(?:\.\d+)?",v) and Decimal(v)>0:
            out.append({"published_period_label":d,"rub_per_litre":v})
    return {"numeric_candidates":out,"decision":"needs_explicit_year_complete_period_and_sample_provenance","limitation":"Daily labels or latest station snapshots cannot automatically be treated as monthly averages; no imputation or assignment of absent year."}
def sanctions(p,url):
    links={}
    for href,label in p.links:
        m=re.fullmatch(r"SDN Changes (\d{4})(?: \(PDF\))?",label,re.I)
        if m:
            u=urllib.parse.urljoin(url,href)
            if urllib.parse.urlsplit(u).scheme=="https":links[m[1]]=u
    return {"archive_years":sorted(links),"archive_links":links,"decision":"requires_event_reconstruction_and_identity_resolution","limitation":"Archive index is not active month-end count; must reconstruct additions/removals and program scope. No names collected."}
def crop(p):
    s=" ".join(" ".join(p.parts).split()).lower()
    return {"winter_small_grains_detected":any(x in s for x in ("small grains","winter grains")),"wheat_mentioned":"wheat" in s,"barley_mentioned":"barley" in s,"federal_government_license_mentioned":"federal government" in s,"rosstat_mentioned":"rosstat" in s,"decision":"not_national_pure_wheat_area","limitation":"Mixed winter grain classes and limited province coverage; no conversion to total wheat area; do not redistribute raster."}
def bankruptcy(p):
    s=" ".join(" ".join(p.parts).split())
    candidates=[]
    for m in re.finditer(r"(\d[\d \u00a0]{0,10})\s+(?:судебных актов|актов)",s,re.I):
        v=int(re.sub(r"\D","",m[1]))
        if v>0 and v not in candidates:candidates.append(v)
    return {"corpus_act_counts":candidates[:10],"decision":"not_unique_first_bankruptcy_decisions","limitation":"Corpus count of acts not first bankruptcies nationwide; requires unique legal entities and final recognition events. No case parties stored."}
def main():
    task=sys.argv[1];assert task in SOURCES
    out=Path("source-output")/task;out.mkdir(parents=True,exist_ok=False)
    records=[];stop=False
    for ident,url in SOURCES[task]:
        row={"source_id":ident,"url":url,"status":"not_attempted"}
        if not stop:
            try:
                p,meta=fetch(url);row.update(meta,status="parsed")
                row["analysis"]=fuel(p) if task=="fuel" else sanctions(p,url) if task=="sanctions" else crop(p) if task=="crop" else bankruptcy(p)
            except urllib.error.HTTPError as e:
                row.update(status="blocked",reason="HTTP_"+str(e.code));stop=True
            except (OSError,ValueError,AssertionError) as e:
                row.update(status="blocked",reason=type(e).__name__+":"+str(e)[:180]);stop=True
        records.append(row)
    result={"task":task,"code":CODES[task],"sources":records,"core_admissions":0}
    dump(out/"result.json",result);print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__":main()
