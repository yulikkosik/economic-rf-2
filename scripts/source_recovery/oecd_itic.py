"""Bounded OECD ITIC metadata audit; never promote estimated margins to actual values."""
import datetime,hashlib,json,pathlib,re,urllib.request,urllib.error,urllib.parse,xml.etree.ElementTree as ET
OUT=pathlib.Path("itic-result");OUT.mkdir()
BASE="https://sdmx.oecd.org/sti-public/rest/"
URL=BASE+"dataflow/OECD.SDD.TPS/DSD_ITIC@DF_ITIC/1.1?references=all"
r={"status":"blocked","source_url":URL,"request_limit":1,"requests":0,"core_admissions":0,"purpose":"Check dimensions, codes and provenance attributes before requesting bilateral data; no modeled values treated as facts.","observed_utc":datetime.datetime.now(datetime.timezone.utc).isoformat()}
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def local(tag):return tag.rsplit("}",1)[-1]
try:
    r["requests"]=1
    req=urllib.request.Request(URL,headers={"Accept":"application/vnd.sdmx.structure+xml;version=2.1","User-Agent":"EconomicRFResearch/1.0"})
    with urllib.request.build_opener(Redirect()).open(req,timeout=40) as f:
        raw=f.read(12_000_001)
    if not 0<len(raw)<=12_000_000:raise ValueError("bounded response exceeded")
    r["sha256"]=hashlib.sha256(raw).hexdigest()
    (OUT/"structure.xml").write_bytes(raw)
    doc=ET.fromstring(raw)
    dims=[];attrs=[];lists=[]
    for el in doc.iter():
        tag=local(el.tag)
        if tag in ("Dimension","TimeDimension","Attribute"):
            item={"id":el.get("id"),"position":el.get("position"),"refs":[{k:v for k,v in x.attrib.items() if k in ("id","agencyID","version","class")} for x in el.iter() if local(x.tag)=="Ref"]}
            (attrs if tag=="Attribute" else dims).append(item)
        elif tag=="Codelist":
            codes=[]
            for c in el:
                if local(c.tag)!="Code":continue
                names=[x.text for x in c if local(x.tag)=="Name" and x.text]
                cid=c.get("id","")
                if cid in ("RUS","BRA","CHE","_T","TOTAL","A","OBS","EST") or any(re.search(r"estimate|reported|observed|total merchandise|Russian Federation|Brazil|Switzerland",x,re.I) for x in names):
                    codes.append({"id":cid,"names":names[:3]})
            lists.append({"id":el.get("id"),"selected_codes":codes[:60]})
    if not dims:raise ValueError("missing SDMX dimensions")
    r.update(status="metadata_retrieved_review_required",dimensions=dims[:80],attributes=attrs[:100],codelists=lists[:100])
except (OSError,ValueError,ET.ParseError) as e:r["reason"]=type(e).__name__+": "+str(e)[:300]
(OUT/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n")
print(json.dumps(r,ensure_ascii=False))
