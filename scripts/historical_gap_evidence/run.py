"""Bounded retrieval of existing public historical evidence; no model or core write."""
import hashlib,json,pathlib,re,sys,urllib.request,urllib.parse,html
from html.parser import HTMLParser
from datetime import datetime,timezone
TASK=sys.argv[1]
OUT=pathlib.Path("target-output");OUT.mkdir()
HOSTS={"www.steelorbis.com","steelorbis.com","www.legislation.gov.uk","legislation.gov.uk"}
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urllib.parse.urlsplit(newurl)
        if u.scheme!="https" or u.hostname not in HOSTS:raise ValueError("unapproved redirect "+str(u.hostname))
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def get(url,cap):
    u=urllib.parse.urlsplit(url)
    if u.scheme!="https" or u.hostname not in HOSTS:raise ValueError("unapproved host")
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0"})
    with urllib.request.build_opener(Redirect()).open(req,timeout=45) as r:
        b=r.read(cap+1)
        if not b or len(b)>cap:raise ValueError("size")
        return b,r.geturl(),r.headers.get("Content-Type","")
def hash(b):return hashlib.sha256(b).hexdigest()
class Extract(HTMLParser):
    def __init__(self,url):
        super().__init__(convert_charrefs=True);self.url=url;self.href=None;self.words=[];self.links=[];self.parts=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.skip+=1
        if tag=="a":self.href=dict(attrs).get("href");self.words=[]
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.skip:self.skip-=1
        if tag=="a" and self.href:
            self.links.append((" ".join(self.words),urllib.parse.urljoin(self.url,self.href)));self.href=None
    def handle_data(self,data):
        if self.skip:return
        s=" ".join(data.split())
        if s:self.parts.append(s)
        if self.href and s:self.words.append(s)
report={"task":TASK,"status":"blocked","retrieved_utc":datetime.now(timezone.utc).isoformat(),"core_admissions":0}
try:
    if TASK=="steel_2002_q4":
        index="https://www.steelorbis.com/steel-prices/steel-matters/ukraine?page=4"
        titles=["Worldwide crude steel output in 2002","Worldwide crude steel production - November 2002","Global crude steel production reaches 733.2 million"]
        b,url,ct=get(index,3_000_000);(OUT/"index.html").write_bytes(b)
        e=Extract(url);e.feed(b.decode("utf-8","replace"))
        found={}
        for title in titles:
            candidates={u for label,u in e.links if title.lower() in label.lower() and urllib.parse.urlsplit(u).hostname in HOSTS}
            if len(candidates)==1:found[title]=next(iter(candidates))
        results=[]
        for i,(title,u) in enumerate(found.items(),1):
            r={"title":title,"url":u,"status":"blocked"}
            try:
                body,final,ct=get(u,3_000_000);(OUT/f"article_{i}.html").write_bytes(body)
                x=Extract(final);x.feed(body.decode("utf-8","replace"))
                relevant=[{"position":n,"context":" ".join(x.parts[max(0,n-2):n+3])[:1000]} for n,p in enumerate(x.parts) if re.search(r"\bRussia\b|\bRussian\b",p,re.I)]
                r.update(status="retrieved_review_required",url=final,sha256=hash(body),russia_mentions=relevant[:30],possible_paywall=any(re.search(r"subscribe to read|members only|log in to read",p,re.I) for p in x.parts))
            except (OSError,ValueError) as exc:r["error"]=str(exc)[:300]
            results.append(r)
        report.update(status="retrieved_review_required" if results else "no_matching_links",index_sha256=hash(b),results=results,missing_titles=[t for t in titles if t not in found],scope="Contemporary secondary publisher, original IISI upstream independence unresolved; no values inferred.")
    else:
        urls={"eu269":"https://www.legislation.gov.uk/eur/2014/269/pdfs/eur_20140269_2014-11-29_en.pdf","eu833":"https://www.legislation.gov.uk/eur/2014/833/pdfs/eur_20140833_2014-12-06_en.pdf"}
        b,url,ct=get(urls[TASK],30_000_000)
        if not b.startswith(b"%PDF-"):raise ValueError("not a PDF")
        (OUT/"source.pdf").write_bytes(b)
        import subprocess
        subprocess.run(["pdftotext","-layout",str(OUT/"source.pdf"),str(OUT/"source.txt")],check=True,timeout=50)
        txt=(OUT/"source.txt").read_text(errors="replace")
        pages=txt.split("\f")
        hits=[i+1 for i,p in enumerate(pages) if re.search(r"ANNEX\s+(I|III|IV|V|VI)\b",p,re.I)]
        report.update(status="retrieved_review_required",url=url,sha256=hash(b),bytes=len(b),pages=len([p for p in pages if p.strip()]),annex_heading_pages=hits,scope="Consolidated historical legal text. Must visually verify annex and first listing identity; no cross-regime counts inferred.")
except (OSError,ValueError,KeyError,ImportError) as e:report["reason"]=str(e)[:500]
(OUT/"result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n");print(json.dumps(report,ensure_ascii=False))
