"""Targeted retrieval of contemporary IISI October–December 2002 reports via trade press.
Only publication evidence; no estimated monthly values, no access-control bypass."""
import hashlib,html,json,pathlib,re,sys,time,urllib.parse,urllib.request,urllib.error
from html.parser import HTMLParser
INDEX="https://www.steelorbis.com/steel-prices/steel-matters/ukraine?page=4"
TARGETS={"october":"global crude steel production reaches 733.2 million","november":"worldwide crude steel production - november 2002","december":"worldwide crude steel output in 2002"}
class Page(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.links=[];self.href=None;self.label=[];self.text=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.skip+=1
        if tag=="a":self.href=dict(attrs).get("href");self.label=[]
        if tag in ("tr","p","div","br","pre","h1","h2","li"):self.text.append("\n")
        if tag in ("td","th"):self.text.append("\t")
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.skip:self.skip-=1
        if tag=="a" and self.href:self.links.append((self.href," ".join(" ".join(self.label).split())));self.href=None
        if tag in ("tr","p","pre"):self.text.append("\n")
    def handle_data(self,data):
        if self.skip:return
        self.text.append(data)
        if self.href:self.label.append(data)
def get(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme!="https" or u.hostname!="www.steelorbis.com":raise ValueError("source host")
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"text/html"}),timeout=25) as r:
        if urllib.parse.urlsplit(r.url).hostname!=u.hostname:raise ValueError("redirect outside source")
        b=r.read(2000001)
    if not b or len(b)>2000000:raise ValueError("response size")
    p=Page();p.feed(b.decode("utf-8",errors="replace"))
    return p,hashlib.sha256(b).hexdigest()
def main(out):
    out.mkdir(parents=True,exist_ok=False);m={"index":INDEX,"core_admissions":0,"results":[]}
    try:
        p,d=get(INDEX);m["index_sha256"]=d
        for period,title in TARGETS.items():
            links=sorted({urllib.parse.urljoin(INDEX,u) for u,t in p.links if title in t.lower()})
            if len(links)!=1:
                m["results"].append({"month":period,"status":"unresolved_link","matching_links":links});continue
            url=links[0];time.sleep(2)
            try:
                article,hash_=get(url)
                txt="".join(article.text)
                lines=[" ".join(x.split()) for x in txt.splitlines() if "russia" in x.lower() or "iisi" in x.lower() or "thousand" in x.lower()]
                result={"month":period,"url":url,"source_sha256":hash_,"status":"review_required","relevant_lines":lines[:20]}
                m["results"].append(result)
            except urllib.error.HTTPError as e:
                m["results"].append({"month":period,"url":url,"status":"blocked","http_status":e.code})
                if e.code in (401,403,429):break
    except (urllib.error.HTTPError,ValueError,OSError) as e:m["status"]="blocked_or_unresolved";m["reason"]=str(e)[:180]
    (out/"summary.json").write_text(json.dumps(m,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(m,ensure_ascii=False))
if __name__=="__main__":main(pathlib.Path(sys.argv[1]))
