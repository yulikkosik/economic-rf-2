import csv,datetime,hashlib,io,json,pathlib,re,sys,urllib.request,calendar
from collections import Counter,defaultdict
out=pathlib.Path("ofac-result");out.mkdir()
plan=json.loads(pathlib.Path("data/source_recovery/ofac_snapshot_plan.json").read_text())
month=sys.argv[1];sha=plan["tasks"][month]
url="https://raw.githubusercontent.com/jeffallen13/ofac/"+sha+"/data/ofac_list.csv"
r={"period":month,"source_commit":sha,"source_url":url,"status":"blocked","core_admissions":0,"requests":0}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
try:
    r["requests"]=1
    with urllib.request.build_opener(NoRedirect()).open(urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0"}),timeout=60) as f:raw=f.read(50_000_001)
    if not 0<len(raw)<=50_000_000:raise ValueError("size")
    r["sha256"]=hashlib.sha256(raw).hexdigest()
    rd=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    required={"Ent_num","Country","Program","Program_cat","Rep_date","add_date","removal_date"}
    if not required.issubset(rd.fieldnames or []):raise ValueError("missing fields")
    end=datetime.date.fromisoformat(month+"-"+str(calendar.monthrange(*map(int,month.split("-")))[1]))
    ids=defaultdict(set);programs=Counter();dates=Counter();ambiguous=set();all_rows=0
    for row in rd:
        all_rows+=1
        if row["Program_cat"]!="SDN":continue
        ident=row["Ent_num"].strip()
        if not re.fullmatch(r"\d+(?:\.0)?",ident):continue
        ident=ident.split(".")[0]
        tags=set(re.findall(r"[A-Z0-9][A-Z0-9-]+",row["Program"].upper()))
        related={x for x in tags if x.startswith(("RUSSIA","UKRAINE-EO","UKRAINE-","CAATSA-RUSSIA"))}
        if not related:continue
        try:
            added=datetime.date.fromisoformat(row["add_date"][:10]);reported=datetime.date.fromisoformat(row["Rep_date"][:10]);removed=datetime.date.fromisoformat(row["removal_date"][:10]) if row["removal_date"].strip() else None
        except ValueError:ambiguous.add(ident);continue
        if added>end or reported>end:continue
        if removed is not None and removed<=end:continue
        ids[ident].update(related);dates[str(reported)]+=1
    for tags in ids.values():programs.update(tags)
    r.update(status="candidate_only",rows_read=all_rows,unique_candidate_ids=len(ids),ambiguous_date_ids=len(ambiguous),program_counts=dict(programs),observation_dates=dict(dates),limitations="Historical archive merges multiple entity-country records and may preserve obsolete programs. Candidate ID counts, not exact current SDN stock; no automatic admission.")
    (out/"candidates.json").write_text(json.dumps({k:sorted(v) for k,v in sorted(ids.items())},indent=2))
except (OSError,ValueError,KeyError) as e:r["reason"]=type(e).__name__+": "+str(e)[:250]
(out/"result.json").write_text(json.dumps(r,indent=2)+"\n");print(json.dumps(r))
