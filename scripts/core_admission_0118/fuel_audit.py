"""Audit provenance before admitting any World Bank fuel observations.
No paid requests, no retries, no admission based merely on publisher.
"""
import hashlib,json,pathlib,re,subprocess,urllib.request,urllib.error,urllib.parse
from datetime import datetime,timezone
URL="https://datacatalogfiles.worldbank.org/ddh-published/0066829/DR0095291/Global_Fuel_Prices_Database_-_Data_Collection_Methodology_%26_Sources.pdf"
out=pathlib.Path("fuel-audit-output");out.mkdir(exist_ok=False)
report={"code":"PETROL_PRICE","source_url":URL,"catalog_url":"https://datacatalog.worldbank.org/search/dataset/0066829/global-fuel-prices-database","retrieved_utc":datetime.now(timezone.utc).isoformat(),"core_admissions":0,"status":"not_admitted","reason":"Country provenance and AI-95 grade not yet established"}
try:
    req=urllib.request.Request(URL,headers={"User-Agent":"EconomicRFResearch/1.0"})
    with urllib.request.urlopen(req,timeout=40) as r:
        if urllib.parse.urlsplit(r.url).hostname!="datacatalogfiles.worldbank.org":raise ValueError("unexpected final host")
        raw=r.read(2_000_001)
    if not raw.startswith(b"%PDF") or len(raw)>2_000_000:raise ValueError("not bounded PDF")
    report["sha256"]=hashlib.sha256(raw).hexdigest()
    pdf=out/"method.pdf";pdf.write_bytes(raw)
    try:
        txt=subprocess.check_output(["pdftotext","-layout",str(pdf),"-"],text=True,timeout=30)
    finally:pdf.unlink(missing_ok=True)
    lines=txt.splitlines()
    matches=[]
    for i,line in enumerate(lines):
        if re.search(r"\bRussian Federation\b|\bRussia\b",line,re.I):
            # Only bounded excerpt around the country-specific entry, not whole text.
            context=" ".join(lines[max(0,i-1):i+3]).split()
            matches.append(" ".join(context[:22]))
    report["country_matches"]=len(matches)
    if matches:report["first_country_excerpt"]=matches[0]
    report["country_context_has_official_source"]=any(re.search(r"rosstat|federal state statistics|statistical service|gks\.ru",x,re.I) for x in matches)
    if report["country_context_has_official_source"]:report["reason"]="Official Russian source indicated in country context; exclude pending exact provenance review"
    else:report["reason"]="Country evidence needs human review; no independent source or exact AI-95 series presumed"
except urllib.error.HTTPError as e:report["reason"]="HTTP_"+str(e.code)
except (ValueError,OSError,subprocess.SubprocessError) as e:report["reason"]=type(e).__name__+":"+str(e)[:150]
(out/"fuel_provenance.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print(json.dumps(report,ensure_ascii=False))
