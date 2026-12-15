"""Source diagnostics from recorded attempts only, never proxy verification or new network traffic."""
import json,pathlib,re,sys
from collections import defaultdict,Counter
from urllib.parse import urlsplit
ROOT=pathlib.Path(".")
def read(p):return json.loads(p.read_text())
def classify(r):
    error=str(r.get("error","")).lower()
    title=str(r.get("title","")).lower()
    if "403" in error or "forbidden" in error:return "access_denied"
    if "certificate_verify_failed" in error or "hostname mismatch" in error:return "tls_error"
    if "429" in error or "too many requests" in error:return "rate_limited"
    if "redirect outside" in error:return "redirect_policy_block"
    if "one moment, please" in title or "just a moment" in title:return "challenge_page"
    if r.get("status") in ("research_extract","partner_series_extracted") and (r.get("rows",0) or r.get("observations",0)):return "numeric_extract"
    if r.get("status") in ("catalog_retrieved","parsed","legal_text_retrieved_review_required","source_phrase_matched_review_required"):return "document_or_metadata"
    return "unresolved"
def build(out):
    events=[]
    def add(path,key,r,url,targets,scope):
        if not url:return
        c=classify(r);host=urlsplit(url).hostname
        if not host:return
        events.append({"checkpoint":str(path),"task":key,"url":url,"host":host,"classification":c,"targets":targets,"scope":scope,"numeric_rows_reported":int(r.get("rows",0) or r.get("observations",0) or 0) if c=="numeric_extract" else 0,"error":r.get("error"),"source_sha256":r.get("source_sha256") or r.get("sha256")})
    p=ROOT/"data/dispatcher/incremental_state.json"
    if p.is_file():
        # Latest dispatcher checkpoint per task; not complete historical attempt count.
        import sys
        sys.path.insert(0,"scripts/dispatcher")
        import pipeline
        for key,e in sorted(read(p)["tasks"].items()):
            if not key.startswith("source_"):continue
            r=e["manifest"];url,codes,kind=pipeline.SOURCES[key[7:]]
            add(p,key,r,r.get("url",url),codes,"latest_dispatcher_checkpoint")
    for p in sorted(ROOT.glob("data/publisher_wave/runs/*/summary.json")):
        for r in read(p).get("results",[]):
            t=r["task"]
            add(p,t["id"],r,t["url"],["SANCTION_ADD"] if t["kind"]=="law" else ["EXPORT","IMPORT"],"publisher_wave")
    for p in sorted(ROOT.glob("data/eu_event_evidence/runs/*/review.json")):
        for r in read(p):
            t=r["task"];add(p,t["id"],r,t["url"],["SANCTION_ADD"],"council_event_wave")
    for p in sorted(ROOT.glob("data/source_qualification_0141/runs/*/summary.json")):
        for r in read(p).get("results",[]):
            add(p,str(r["task"]),r,r.get("url"),str(r.get("code","")).split("/"),"source_qualification")
    assert len({(e["checkpoint"],e["task"]) for e in events})==len(events)
    groups=defaultdict(list)
    for e in events:groups[e["host"]].append(e)
    hosts=[]
    for host,rr in sorted(groups.items()):
        c=Counter(e["classification"] for e in rr)
        hosts.append({"host":host,"recorded_checks":len(rr),"classification_counts":dict(sorted(c.items())),"numeric_extract_checks":c["numeric_extract"],"numeric_rows_reported_not_deduplicated":sum(e["numeric_rows_reported"] for e in rr),"targets":sorted({t for e in rr for t in e["targets"] if t}),"recommendation":"review_specific_url_and_permissions" if c["access_denied"] or c["tls_error"] or c["rate_limited"] or c["challenge_page"] or c["redirect_policy_block"] else "review_numeric_scope" if c["numeric_extract"] else "identify_direct_dataset_not_homepage"})
    summary={"checks":len(events),"hosts":len(hosts),"classification_counts":dict(sorted(Counter(e["classification"] for e in events).items())),"hosts_detail":hosts,"events":events,"core_admissions":0,"scope":"Recorded source checks from selected archives. A numeric extraction is not proof of independence. Do not infer host-wide denial or retry blocked URLs without a new basis. Counts overlap and do not represent unique economic observations."}
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k not in ("hosts_detail","events")}))
if __name__=="__main__":
    assert classify({"status":"catalog_retrieved","title":"One moment, please..."})=="challenge_page"
    assert classify({"status":"partner_series_extracted","observations":7})=="numeric_extract"
    assert classify({"status":"blocked","error":"HTTP Error 403: Forbidden"})=="access_denied"
    build(pathlib.Path(sys.argv[1]))
