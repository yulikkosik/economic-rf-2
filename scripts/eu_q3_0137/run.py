"""Verify scoped 2014-Q3 EU first listings against official legal snapshots and acts."""
import csv, hashlib, json, os, re, urllib.request, urllib.error, urllib.parse, unicodedata
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from datetime import datetime, timezone
BASE="https://eur-lex.europa.eu"
SEP=BASE+"/eli/reg/2014/269/2014-09-12/eng"
NOV=BASE+"/eli/reg/2014/269/2014-11-29/eng"
ACTS=[("753","2014-07-12",11),("810","2014-07-25",33),("826","2014-07-30",11),("961","2014-09-12",24)]
def need(c,m):
    if not c:raise ValueError(m)
def dump(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
class Rows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.stack=[];self.rows=[]
    def handle_starttag(self,t,a):
        if t=="tr":self.stack.append([[],None])
        elif t in ("td","th") and self.stack:self.stack[-1][1]=[]
        elif t in ("p","br","div") and self.stack and self.stack[-1][1] is not None:self.stack[-1][1].append(" ")
    def handle_data(self,d):
        if self.stack and self.stack[-1][1] is not None:self.stack[-1][1].append(d)
    def handle_endtag(self,t):
        if t in ("td","th") and self.stack and self.stack[-1][1] is not None:
            self.stack[-1][0].append(" ".join("".join(self.stack[-1][1]).split()));self.stack[-1][1]=None
        elif t=="tr" and self.stack:
            a,_=self.stack.pop();self.rows.append(a)
def norm(s):return " ".join(unicodedata.normalize("NFKC",s).casefold().split())
def parse(raw):
    p=Rows();p.feed(raw.decode("utf-8",errors="replace"));out=[]
    for a in p.rows:
        if len(a)<4:continue
        m=re.fullmatch(r"(\d{1,4})[.)]?",a[0].strip())
        d=re.fullmatch(r"(\d{1,2})[./](\d{1,2})[./](2014)",a[-1].strip())
        if m and d and a[1]:
            out.append({"ordinal":int(m[1]),"name":a[1],"date":f"2014-{int(d[2]):02d}-{int(d[1]):02d}"})
    return out
def fetch(url,out,tag):
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0","Accept":"text/html"})
    with urllib.request.urlopen(req,timeout=30) as r:
        need(urllib.parse.urlsplit(r.url).hostname=="eur-lex.europa.eu","unexpected host")
        b=r.read(3_000_001);need(0<len(b)<=3_000_000,"size")
    (out/(tag+".html")).write_bytes(b)
    return b,{"url":url,"sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b),"retrieved_utc":datetime.now(timezone.utc).isoformat()}
def main():
    run=os.environ["GITHUB_RUN_ID"];need(run.isdigit(),"run")
    out=Path("data/eu_q3_0137/runs")/(run+"-1");out.mkdir(parents=True,exist_ok=False)
    meta={"status":"blocked","core_admissions":0,"sources":[]}
    try:
        b,m=fetch(SEP,out,"september");meta["sources"].append(m)
        rows=parse(b)
        need(len(rows)==142 and [r["ordinal"] for r in rows]==list(range(1,143)),"September annex ordinal coverage")
        need(len(set(norm(r["name"]) for r in rows))==142,"duplicate name")
        new=[r for r in rows if "2014-07-01"<=r["date"]<="2014-09-30"]
        need([r["ordinal"] for r in new]==list(range(64,143)),"new ordinal range")
        expected=Counter({d:n for _,d,n in ACTS});need(Counter(r["date"] for r in new)==expected,"date count")
        b,m=fetch(NOV,out,"november");meta["sources"].append(m)
        later=parse(b)
        later_q3=[r for r in later if "2014-07-01"<=r["date"]<="2014-09-30"]
        need(len(later_q3)==79 and Counter(r["date"] for r in later_q3)==expected,"quarter completeness from later version")
        # A consolidated table can contain revised labels. Flag any change instead of silently accepting it.
        need({norm(r["name"]) for r in later_q3}=={norm(r["name"]) for r in new},"later identity names changed")
        for number,date,n in ACTS:
            url=BASE+"/legal-content/EN/TXT/?uri=CELEX:32014R"+number.zfill(4)
            b,m=fetch(url,out,"act_"+number);meta["sources"].append(m)
            ar=parse(b)
            # Some acts use separate person/entity numbering. Compare normalized names, not ordinal.
            ar=[r for r in ar if r["date"]==date]
            need(len(ar)==n and {norm(r["name"]) for r in ar}=={norm(r["name"]) for r in new if r["date"]==date},"act count/identity mismatch "+number)
        with (out/"first_listings.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=["ordinal","name","date"]);w.writeheader();w.writerows(new)
        meta.update(status="source_verified_pending_admission_review",new_subjects=79,monthly={"2014-07":55,"2014-08":0,"2014-09":24},quarter=79,scope="Annex I Regulation 269/2014 only; name-level distinctness; not all EU regimes")
    except (OSError,ValueError,AssertionError) as e:meta["reason"]=type(e).__name__+":"+str(e)[:180]
    dump(out/"summary.json",meta);print(json.dumps(meta,ensure_ascii=False))
if __name__=="__main__":main()
