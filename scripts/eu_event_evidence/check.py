import hashlib,json,pathlib,re,sys,urllib.request,urllib.error
from datetime import datetime,timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit
class Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.skip=0;self.text=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","noscript","svg","template"):self.skip+=1
    def handle_endtag(self,tag):
        if tag in ("script","style","noscript","svg","template"):self.skip=max(0,self.skip-1)
    def handle_data(self,d):
        if not self.skip:self.text.append(d)
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urlsplit(newurl)
        if u.scheme!="https" or u.hostname!="www.consilium.europa.eu":raise ValueError("redirect not permitted")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
task=next(x for x in json.loads(pathlib.Path("scripts/eu_event_evidence/sources.json").read_text()) if x["id"]==sys.argv[1])
result={"task":task,"core_admitted":False,"status":"blocked"}
try:
    request=urllib.request.Request(task["url"],headers={"User-Agent":"EconomicResearchEvidence/1.0","Accept":"text/html"})
    with urllib.request.build_opener(Redirect()).open(request,timeout=25) as r:
        if "html" not in r.headers.get("Content-Type","").lower():raise ValueError("unexpected content type")
        raw=r.read(5000001);final=r.geturl()
    if len(raw)>5000000:raise ValueError("response too large")
    parser=Parser();parser.feed(raw.decode("utf-8",errors="replace"))
    text=" ".join(" ".join(parser.text).split())
    if "territorial integrity" not in text.lower():raise ValueError("scope not detected")
    if "verify that you're not a robot" in text.lower():raise ValueError("verification interstitial")
    match=re.search(re.escape(task["phrase"]),text,re.I)
    result.update(source_sha256=hashlib.sha256(raw).hexdigest(),text_sha256=hashlib.sha256(text.encode()).hexdigest(),retrieved_utc=datetime.now(timezone.utc).isoformat(),final_url=final,phrase_match=bool(match),status="source_phrase_matched_review_required" if match else "unresolved_phrase")
    if match:result["evidence_span"]=[match.start(),match.end()]
except (OSError,ValueError) as e:result["error"]=str(e)
out=pathlib.Path("event-output");out.mkdir()
(out/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False))
