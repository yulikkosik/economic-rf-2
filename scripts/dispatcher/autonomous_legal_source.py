#!/usr/bin/env python3
"""Independent EU legal-source retrieval and conservative one-cell candidate extractor.
Does not infer zero from missing documents. Never changes canonical tables without review.
"""
import csv, hashlib, json, pathlib, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser

ROOT=pathlib.Path("reports/block0051")
REVIEW=ROOT/"eu_2022_sep_review.json"
def source_url(act):
    year,number=act.split("/")
    return "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:3"+year+"R"+number

class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.in_html=False
        self.skip=0
    def handle_starttag(self, tag, attrs):
        if tag in ("html","head","body"):self.in_html=True
        if tag in ("script","style"):self.skip+=1
    def handle_endtag(self, tag):
        if tag in ("script","style") and self.skip:self.skip-=1
    def handle_data(self, data):
        if not self.skip:self.parts.append(data)

def classify_document(raw, url):
    """Reject challenge pages before treating them as legal evidence."""
    parser=_Text()
    parser.feed(raw.decode("utf-8",errors="replace"))
    sample=re.sub(r"\s+"," "," ".join(parser.parts)).strip()
    if re.search(r"javascript is disabled|verify that you.are not a robot|enable javascript and then reload|captcha|access denied",sample,re.I):
        raise ValueError("SOURCE_BLOCKED: EUR-Lex returned an anti-bot/challenge page, not a legal act: "+url)
    if not parser.in_html:
        raise ValueError("SOURCE_NOT_HTML: EUR-Lex response is not an HTML document: "+url)
    if len(sample)<500:
        raise ValueError("SOURCE_NOT_DOCUMENT: response too short for legal act: "+url)
    return sample

def fetch(url):
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFIndependentResearch/1.0","Accept":"text/html,application/xhtml+xml"})
    with urllib.request.urlopen(req,timeout=30) as response:
        final=urllib.parse.urlsplit(response.url)
        if final.scheme!="https" or final.hostname!="eur-lex.europa.eu":
            raise ValueError("unapproved EUR-Lex redirect: "+response.url)
        content=response.read(4_000_001)
        if not content or len(content)>4_000_000:raise ValueError("empty or oversized primary document")
        return content, response.url

def verify_act_identity(page, act):
    year,number=act.split("/")
    identifier=r"\b"+re.escape(year)+r"\s*/\s*"+re.escape(number)+r"\b"
    reverse=r"\b"+re.escape(number)+r"\s*/\s*"+re.escape(year)+r"\b"
    celex=r"\bCELEX\s*[:=]\s*3"+re.escape(year)+r"R"+re.escape(number)+r"\b"
    if not re.search(r"(?:%s|%s|%s)"%(identifier,reverse,celex),page,re.I):
        raise ValueError("SOURCE_WRONG_ACT: legal act identifier missing in original document")

def enforce_admission_gate(result, validate_only=False):
    if not validate_only and result["new_cells"]<1:
        raise SystemExit("NO_NEW_CELL: canonical admission requires at least one new cell")

def main(validate_only=False):
    review=json.loads(REVIEW.read_text())
    assert review["period"]=="2022-09" and review["value"]==3
    assert [x["act"] for x in review["sources"]]==["2022/1446","2022/1529"]
    evidence=[]
    for item in review["sources"]:
        url=source_url(item["act"])
        raw,final=fetch(url)
        pathlib.Path("autonomous-evidence").mkdir(exist_ok=True)
        (pathlib.Path("autonomous-evidence")/(item["act"].replace("/","_")+".html")).write_bytes(raw)
        page=classify_document(raw,final)
        verify_act_identity(page,item["act"])
        if "269/2014" not in page and "269/2014" not in raw.decode("utf-8",errors="replace"):
            raise ValueError("wrong sanctions regime")
        if item["action"]=="add":
            if not re.search(r"(three persons|3 persons|three individuals|3 individuals)",page,re.I):
                raise ValueError("cannot independently verify three new first listings")
        else:
            if not re.search(r"(amend|updated|update|delete|deleted)",page,re.I):
                raise ValueError("amendment source not identifiable")
        evidence.append({"act":item["act"],"review_url":item["url"],"url":final,"retrieved_date":datetime.now(timezone.utc).date().isoformat(),"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"source_checked":True})
    with (ROOT/"table1.csv").open(newline="") as f:
        rows=[r for r in csv.DictReader(f) if r["code"]=="SANCTION_ADD"]
    if len(rows)!=1:raise ValueError("ambiguous SANCTION_ADD row in Table #1")
    row=rows[0]
    result={"time":datetime.now(timezone.utc).isoformat(),"candidate":{"code":"SANCTION_ADD","period":"2022-09","value":3},"primary_evidence":evidence,"existing_cell":row["2022-09"],"new_cells":0,"mode":"source_validation_only_not_admission" if validate_only else "admission_candidate_check","status":"already_present" if row["2022-09"]=="3" else "requires_new_admission","scope":"Independent source fetch; not proof of complete monthly EU amendment coverage"}
    pathlib.Path("autonomous-evidence").mkdir(exist_ok=True)
    pathlib.Path("autonomous-evidence/result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))
    enforce_admission_gate(result,validate_only)
if __name__=="__main__":
    args=sys.argv[1:]
    if args not in ([],["--validate-only"]):
        raise SystemExit("usage: autonomous_legal_source.py [--validate-only]")
    main(validate_only=args==["--validate-only"])
