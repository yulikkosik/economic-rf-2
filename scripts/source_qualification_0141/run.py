"""Four independent-source qualifications, without unreviewed canonical promotion."""
import hashlib,json,pathlib,re,sys,urllib.request,urllib.error,urllib.parse
from html.parser import HTMLParser
from datetime import datetime,timezone
SOURCES={
"nightlights_history":("https://essd.copernicus.org/articles/18/3449/2026/","ACTIVITY_LIGHT"),
"nightlights_access":("https://raw.githubusercontent.com/worldbank/blackmarble-stata/main/README.md","ACTIVITY_LIGHT"),
"crop_method":("https://cloud.cropwatch.com.cn/web/report/detail?id=219&sectionId=5246","CROP_AREA"),
"household_panel":("https://atlaslongitudinaldatasets.ac.uk/datasets/rlms-hse","REAL_INCOME/WAGE_MEDIAN/EMP_RATE")}
CHECKS={
"nightlights_history":["1992","2024","500","monthly","VIIRS","DMSP","gas flare","fire","built-up","cloud","data availability","10.25442/hku.31321315"],
"nightlights_access":["monthly","annual","VNP46","country","administrative","mean","sum","snow","quality","s3","ISO3"],
"crop_method":["last year","previous year","regression","crop area","cropped arable land","NDVI","official","FAO","statistics","supervised classification"],
"household_panel":["annual","1994","representative","household","individual","Dataverse","public","income","employment","weight","quarterly"]}
class Page(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[];self.links=[];self.hidden=0
    def handle_starttag(self,t,a):
        if t in ("script","style"):self.hidden+=1
        if t=="a":self.links.append(dict(a).get("href",""))
    def handle_endtag(self,t):
        if t in ("script","style"):self.hidden=max(0,self.hidden-1)
    def handle_data(self,s):
        if not self.hidden:self.parts.append(s)
def main():
    task=sys.argv[1];url,code=SOURCES[task]
    out=pathlib.Path("qualification-output")/task;out.mkdir(parents=True,exist_ok=False)
    meta={"task":task,"code":code,"url":url,"core_admissions":0,"retrieved_utc":datetime.now(timezone.utc).isoformat()}
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"text/html,text/plain"})
        with urllib.request.urlopen(req,timeout=40) as r:
            raw=r.read(3000001);final=urllib.parse.urlsplit(r.url)
            if final.scheme!="https" or len(raw)>3000000:raise ValueError("invalid response scope")
        html=raw.decode("utf-8",errors="replace")
        if "challenge-container" in html or "awswaf.com" in html[:10000]:raise ValueError("access challenge")
        if task=="nightlights_access":
            plain=html;links=re.findall(r"https://[^\s\])>]+",html)
        else:
            p=Page();p.feed(html);plain=" ".join(" ".join(p.parts).split());links=p.links
        if len(plain)<400:raise ValueError("insufficient substantive content")
        flags={s:s.casefold() in plain.casefold() for s in CHECKS[task]}
        relevant=[]
        for link in links:
            u=urllib.parse.urlsplit(urllib.parse.urljoin(url,link))
            if u.scheme!="https" or u.username or u.password:continue
            # Do not publish signed URLs, tracking parameters or credentials.
            stable=urllib.parse.urlunsplit(u._replace(query="",fragment=""))
            if any(k in stable.lower() for k in ("doi.org","dataverse","figshare","zenodo","hku.","blackmarble","data.cpc.unc.edu","s3.amazonaws","/data/","/dataset","/download","worldbank.org")) and stable not in relevant:relevant.append(stable)
        decisions={
          "nightlights_history":"Candidate satellite reconstruction; verify the independent raster source, fixed built-area mask, fire/flaring exclusion and historical comparability before calculating a national series.",
          "nightlights_access":"Candidate tabular satellite source; administrative aggregation does not prove fixed built-area coverage or exclusion of flares. Inspect schema and access terms before data acquisition.",
          "crop_method":"Methodological evidence only. Determine the provenance of prior-year crop-area baseline and training targets; satellite regressions alone do not establish independence.",
          "household_panel":"Candidate academic microdata; annual survey waves cannot be interpolated into quarterly or monthly observations. Confirm weights, fieldwork dates and net-income definitions; never publish respondent data."}
        meta.update(status="parsed",bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),final_url=urllib.parse.urlunsplit(final._replace(query="",fragment="")),checks=flags,relevant_links=relevant[:30],decision=decisions[task])
    except urllib.error.HTTPError as e:meta.update(status="blocked",reason="HTTP_"+str(e.code))
    except (OSError,ValueError) as e:meta.update(status="blocked",reason=type(e).__name__+":"+str(e)[:160])
    (out/"result.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(meta,ensure_ascii=False))
if __name__=="__main__":main()
