"""2019 and January 2020 complementary legal evidence recovery, strictly bounded to four public archive PDFs."""
import hashlib,json,pathlib,re,subprocess,sys,urllib.request,urllib.parse,urllib.error
from datetime import datetime,timezone
TASKS={
 "snapshot_2020_march":("2014/269","eur_20140269_2020-03-14_en.pdf"),
 "snapshot_2020_september":("2014/269","eur_20140269_2020-09-12_en.pdf"),
 "amendment_2020_september":("2020/1267","eur_20201267_adopted_en.pdf"),
 "add_2020_october":("2020/1367","eur_20201367_adopted_en.pdf")
}
task=sys.argv[1];prefix,filename=TASKS[task]
url="https://www.legislation.gov.uk/eur/"+prefix+"/pdfs/"+filename
if task=="add_2020_october":url="https://eur-lex.europa.eu/eli/reg_impl/2020/1367/oj/eng/pdf"
out=pathlib.Path("legal2020_gap");out.mkdir()
r={"task":task,"url":url,"retrieved_utc":datetime.now(timezone.utc).isoformat(),"status":"blocked","core_admissions":0,"scope":"Official archived EU law; name-level review needed; no zero inferred"}
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urllib.parse.urlsplit(newurl)
        if u.scheme!="https" or u.hostname not in ("www.legislation.gov.uk","legislation.gov.uk","eur-lex.europa.eu"):raise ValueError("unapproved redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
try:
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0"})
    with urllib.request.build_opener(Redirect()).open(req,timeout=35) as resp:
        raw=resp.read(15_000_001);final=resp.geturl()
    if not raw.startswith(b"%PDF-") or len(raw)>15_000_000:raise ValueError("not a bounded PDF")
    (out/"source.pdf").write_bytes(raw)
    r.update(final_url=final,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
    subprocess.run(["pdftotext","-layout",str(out/"source.pdf"),str(out/"source.txt")],check=True,timeout=40)
    txt=(out/"source.txt").read_text(errors="replace")
    pages=[p for p in txt.split("\f") if p.strip()]
    if not re.search(r"201[6-9]|2020",txt) or len(txt)<400:raise ValueError("document text not recognized")
    hits=[]
    for i,p in enumerate(pages):
        lines=p.splitlines()
        for j,l in enumerate(lines):
            if re.search(r"shall be (added|deleted|replaced|amended)|are (added|deleted|replaced)|following (persons|entities)|ANNEX",l,re.I):
                hits.append({"page":i+1,"line":j+1,"context":" ".join(lines[max(0,j-1):j+3]).strip()[:650]})
    r.update(status="retrieved_review_required",pages=len(pages),text_sha256=hashlib.sha256((out/"source.txt").read_bytes()).hexdigest(),legal_operation_excerpts=hits[:100])
    # Preserve page references for independent visual review, not a claim of completed review.
    selected=sorted({1,*[x["page"] for x in hits[:12]]})
    for n in selected[:8]:
        subprocess.run(["pdftoppm","-f",str(n),"-l",str(n),"-singlefile","-r","100","-png",str(out/"source.pdf"),str(out/f"page-{n}")],check=True,timeout=30)
except (OSError,ValueError,subprocess.SubprocessError) as e:r["reason"]=str(e)[:350]
(out/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n");print(json.dumps(r,ensure_ascii=False))
