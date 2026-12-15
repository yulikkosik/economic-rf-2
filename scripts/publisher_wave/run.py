"""Official publisher acquisition: legal act evidence and UK partner trade, never core admission."""
import csv,hashlib,io,json,pathlib,re,sys,urllib.request
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urlsplit
TASKS=json.loads(pathlib.Path("scripts/publisher_wave/sources.json").read_text())
task=next(t for t in TASKS if t["id"]==sys.argv[1])
out=pathlib.Path("publisher-output");out.mkdir()
result={"task":task,"status":"blocked","core_admissions":0}
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urlsplit(newurl)
        allowed={"publications.europa.eu","op.europa.eu","www.ons.gov.uk"}
        if u.scheme!="https" or u.hostname not in allowed:raise ValueError("redirect outside approved official publisher")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
class Table(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[];self.text=[];self.row=None;self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=="tr":self.row=[]
        if tag in ("td","th") and self.row is not None:self.cell=[]
    def handle_endtag(self,tag):
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join(" ".join(self.cell).split()));self.cell=None
        if tag=="tr" and self.row is not None:
            if self.row:self.rows.append(self.row)
            self.row=None
    def handle_data(self,s):
        self.text.append(s)
        if self.cell is not None:self.cell.append(s)
def sha(b):return hashlib.sha256(b).hexdigest()
def legal(raw):
    p=Table();p.feed(raw.decode("utf-8",errors="strict"))
    text=" ".join(" ".join(p.text).split())
    if "verify that you're not a robot" in text.lower():raise ValueError("verification interstitial")
    if not re.search(r"\b269/2014\b",text):raise ValueError("target regulation missing")
    if not re.search(r"\bANNEX\b",text,re.I):raise ValueError("annex missing")
    if len(text)<1000:raise ValueError("insufficient legal text")
    # The original public EU legal text can be reviewed. Do not count all numbered
    # rows as additions: separate amendments, headings, removals and aliases.
    rows=[]
    for i,r in enumerate(p.rows):
        if len(r)>=2 and any(re.fullmatch(r"\d+\.?",v.strip()) for v in r[:1]):
            rows.append({"table_row":i,"cells":r})
    (out/"numbered_rows.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    return {"status":"legal_text_retrieved_review_required","text_sha256":sha(text.encode()),"numbered_table_rows":len(rows),"scope":"Annex rows are candidates; no assertion of unique new listings."}
def ons(raw):
    data=list(csv.reader(io.StringIO(raw.decode("utf-8-sig",errors="strict"))))
    meta={r[0].strip():r[1].strip() for r in data[:20] if len(r)>=2}
    title=meta.get("Title","")
    if "russia" not in title.lower() or meta.get("CDID","").lower()!=task["series"]:raise ValueError("series identity mismatch")
    if "trade in goods" not in title.lower() and "goods & services" not in title.lower():raise ValueError("unexpected series scope")
    rows=[];seen=set()
    for i,r in enumerate(data,1):
        if len(r)<2:continue
        period=r[0].strip();value=r[1].strip()
        if re.fullmatch(r"\d{4}",period):freq="annual"
        elif re.fullmatch(r"\d{4}\s+Q[1-4]",period):freq="quarterly"
        elif re.fullmatch(r"\d{4}\s+[A-Z]{3}",period):freq="monthly"
        else:continue
        if int(period[:4])<1991 or not value:continue
        try:v=Decimal(value)
        except InvalidOperation:continue
        if not v.is_finite():continue
        if (freq,period) in seen:raise ValueError("duplicate observation")
        seen.add((freq,period))
        rows.append({"period_as_published":period,"frequency":freq,"value":str(v),"csv_record":i})
    if not rows:raise ValueError("no observations")
    with (out/"observations.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["period_as_published","frequency","value","csv_record"]);w.writeheader();w.writerows(rows)
    return {"status":"partner_series_extracted","metadata":{k:meta[k] for k in ("Title","CDID","Source dataset ID","PreUnit","Unit","Release Date","Next release") if k in meta},"observations":len(rows),"frequency_counts":{f:sum(r["frequency"]==f for r in rows) for f in ("monthly","quarterly","annual")},"scope":"UK balance-of-payments partner data, not Russian national totals; frequencies overlap; retain published units and vintage."}
try:
    accept="application/xhtml+xml" if task["kind"]=="law" else "text/csv"
    req=urllib.request.Request(task["url"],headers={"User-Agent":"EconomicEvidenceResearch/1.0","Accept":accept,"Accept-Language":"eng" if task["kind"]=="law" else "en"})
    with urllib.request.build_opener(Redirect()).open(req,timeout=30) as r:
        raw=r.read(8000001);final=r.geturl();ctype=r.headers.get("Content-Type","")
    if not raw or len(raw)>8000000:raise ValueError("size cap")
    result.update(source_sha256=sha(raw),retrieved_utc=datetime.now(timezone.utc).isoformat(),final_url=final,content_type=ctype,bytes=len(raw))
    if task["kind"]=="law":
        if "html" not in ctype.lower() and "xml" not in ctype.lower():raise ValueError("not legal HTML/XML")
        result.update(legal(raw))
    else:
        if "html" in ctype.lower():raise ValueError("not CSV")
        result.update(ons(raw))
except (OSError,ValueError,UnicodeError,csv.Error) as e:result["error"]=str(e)
(out/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False))
