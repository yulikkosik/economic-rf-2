#!/usr/bin/env python3
"""Independent EU legal-source retrieval and conservative one-cell candidate extractor.
Does not infer zero from missing documents. Never changes canonical tables without review.
"""
import csv, hashlib, html, json, pathlib, re, sys, urllib.request
from datetime import datetime, timezone

ROOT=pathlib.Path("reports/block0051")
REVIEW=ROOT/"eu_2022_sep_review.json"
URLS=[
    "https://eur-lex.europa.eu/eli/reg_impl/2022/1446/oj/eng",
    "https://eur-lex.europa.eu/eli/reg_impl/2022/1529/oj/eng",
]
def fetch(url):
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFIndependentResearch/1.0","Accept":"text/html,application/xhtml+xml"})
    with urllib.request.urlopen(req,timeout=30) as response:
        if not response.url.startswith("https://"): raise ValueError("non-HTTPS redirect")
        content=response.read(4_000_001)
        if not content or len(content)>4_000_000:raise ValueError("empty or oversized primary document")
        return content, response.url
def main():
    review=json.loads(REVIEW.read_text())
    assert review["period"]=="2022-09" and review["value"]==3
    assert [x["url"] for x in review["sources"]]==URLS
    evidence=[]
    for item in review["sources"]:
        raw,final=fetch(item["url"])
        page=html.unescape(re.sub(r"<[^>]+>"," ",raw.decode("utf-8",errors="replace")))
        page=re.sub(r"\\s+"," ",page)
        number=item["act"].split("/")[1]
        if number not in page and item["act"] not in page:raise ValueError("legal act identifier missing in source")
        if "269/2014" not in page and "269/2014" not in raw.decode("utf-8",errors="replace"):
            raise ValueError("wrong sanctions regime")
        if item["action"]=="add":
            if not re.search(r"(three persons|3 persons|three individuals|3 individuals)",page,re.I):
                raise ValueError("cannot independently verify three new first listings")
        else:
            if not re.search(r"(amend|updated|update|delete|deleted)",page,re.I):
                raise ValueError("amendment source not identifiable")
        evidence.append({"act":item["act"],"url":final,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"source_checked":True})
    with (ROOT/"table1.csv").open(newline="") as f:
        row=next(r for r in csv.DictReader(f) if r["code"]=="SANCTION_ADD")
    result={"time":datetime.now(timezone.utc).isoformat(),"candidate":{"code":"SANCTION_ADD","period":"2022-09","value":3},"primary_evidence":evidence,"existing_cell":row["2022-09"],"new_cells":0,"status":"already_present" if row["2022-09"]=="3" else "requires_new_admission","scope":"Independent source fetch; not proof of complete monthly EU amendment coverage"}
    pathlib.Path("autonomous-evidence").mkdir(exist_ok=True)
    pathlib.Path("autonomous-evidence/result.json").write_text(json.dumps(result,indent=2)+"\\n")
    print(json.dumps(result))
    if result["existing_cell"]:raise SystemExit("NO_NEW_CELL: reviewed source is already admitted; never double-count")
if __name__=="__main__":main()
