"""Read-only evidence index: provenance-preserving archive inventory, not core admission."""
import csv,hashlib,json,os,pathlib,sys,time
ROOT=pathlib.Path(".")
STATE=ROOT/"data/evidence_index/latest.json"
SCRIPT=ROOT/"scripts/evidence_index/build.py"
# Include primary archived extracts and curated evidence; exclude duplicated audits,
# forecasts, catalogs, queue outputs, and prior index products.
PATTERNS=[
 "data/publisher_wave/runs/*/ons_*/observations.csv",
 "data/publisher_wave/runs/*/ons_*/result.json",
 "data/firecrawl_economic/runs/*/candidates.csv",
 "data/research_products/crea_*.json",
 "data/research_products/runs/*/agriculture_candidates.csv",
 "data/parallel_research_0103/japan_oct2026.csv",
 "data/price_research/verified_source_candidates_*.csv",
 "data/price_research/runs/*/fuel_consolidated.csv",
 "data/price_research/runs/*/retail/*.csv",
 "data/price_match_0139/runs/*/matched/*.csv",
 "data/bulk_expansion/runs/*/*/data.csv",
 "data/bulk_v4/runs/*/*/data.csv",
 "data/bulk_ingest/runs/*/*/data.csv",
 "data/brazil_fob_0124/runs/*/monthly.csv",
 "data/brazil_december_0126/runs/*/monthly.csv",
 "data/gemini/wage_arrears/*.csv",
 "data/raw/**/*.csv",
 "data/external_research/runs/*/nasa_*/climate.csv",
 "data/nightlight_extract_0147/runs/*/**/*.csv",
 "data/external_workers/shared_queue/swiss_candidates.csv",
 "data/external_workers/eurostat/runs/*/observations.csv",
 "data/external_workers/eurostat/runs/*/result.json",
 "data/external_workers/eurostat_sectors/runs/*/observations.csv",
 "data/external_workers/eurostat_sectors/runs/*/result.json",
]
def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(o):return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"))
def inputs():
    files=sorted({p for pat in PATTERNS for p in ROOT.glob(pat) if p.is_file() and not p.is_symlink()})
    # Include the single current, hash-verified USDA extract, not every historical snapshot.
    state=ROOT/"data/dispatcher/incremental_state.json"
    if state.is_file():
        e=json.loads(state.read_text()).get("tasks",{}).get("source_usda")
        if e and e["manifest"].get("status")=="research_extract":
            import re
            assert re.fullmatch(r"\d+-\d+",e["run"])
            folder=ROOT/"data/dispatcher/runs"/e["run"]/"source_usda"
            m=folder/"manifest.json";p=folder/"usda_russia.csv"
            assert json.loads(m.read_text())==e["manifest"] and sha(p.read_bytes())==e["manifest"]["files"][p.name]
            files=sorted(set(files+[m,p]))
    for p in files:
        if p.name=="observations.csv" and p.parts[:2]==("data","external_workers") and p.parts[2] in ("eurostat","eurostat_sectors"):
            m=p.parent/"result.json";raw=p.parent/"response.json"
            assert m in files and raw.is_file()
            meta=json.loads(m.read_text())
            assert meta["status"]=="parsed" and meta["core_admissions"]==0 and sha(raw.read_bytes())==meta["source_sha256"]
    return {str(p):sha(p.read_bytes()) for p in files}
def fingerprint(files):
    return sha(canonical({"files":files,"script":sha(SCRIPT.read_bytes()),"duckdb":"1.4.5"}).encode())
def plan():
    files=inputs();key=fingerprint(files)
    old=json.loads(STATE.read_text()) if STATE.exists() else {}
    due=key!=old.get("input_sha256") or time.time()-old.get("built_epoch",0)>=7*86400
    return {"fingerprint":key,"files":files,"build":due,"reason":"changed_or_weekly_refresh" if due else "identical_inputs"}
def records(p):
    if p.suffix==".json":
        data=json.loads(p.read_text())
        rows=data.get("rows") if isinstance(data,dict) else None
        if isinstance(rows,list):
            for i,r in enumerate(rows,1):
                if isinstance(r,dict):yield i,r
        return
    with p.open(newline="",encoding="utf-8-sig") as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames):raise ValueError("invalid header "+str(p))
        for i,r in enumerate(reader,1):
            if None in r or any(v is None for v in r.values()):raise ValueError("malformed CSV "+str(p))
            yield i,r
def source_url(row,metadata):
    task=metadata.get("task")
    task_url=task.get("url","") if isinstance(task,dict) else ""
    return str(row.get("source_url") or row.get("url") or metadata.get("url") or task_url or "")
def selftest():
    assert source_url({},{"task":"source_usda","url":"https://example.org/usda"})=="https://example.org/usda"
    assert source_url({},{"task":{"url":"https://example.org/ons"}})=="https://example.org/ons"
    assert source_url({"source_url":"https://example.org/row"},{"task":"source_usda","url":"https://example.org/usda"})=="https://example.org/row"
    assert source_url({},{"task":"source_usda"})==""
    assert source_url({},{"task":None})==""
def build(out):
    selftest()
    import duckdb
    out.mkdir(parents=True,exist_ok=False)
    files=inputs();key=fingerprint(files)
    db=duckdb.connect(str(out/"evidence.duckdb"))
    db.execute("CREATE TABLE source_file(path VARCHAR PRIMARY KEY,sha256 VARCHAR,record_count BIGINT,metadata_json VARCHAR)")
    db.execute("CREATE TABLE evidence(path VARCHAR,record_number BIGINT,file_sha256 VARCHAR,record_sha256 VARCHAR,family VARCHAR,period VARCHAR,metric VARCHAR,unit VARCHAR,value_raw VARCHAR,source_url VARCHAR,review_status VARCHAR,payload_json VARCHAR,PRIMARY KEY(path,record_number))")
    db.execute("BEGIN")
    total=0
    for name,digest in files.items():
        p=pathlib.Path(name);metadata={}
        if name.endswith("/observations.csv") and p.parent.name.startswith("ons_"):
            side=p.parent/"result.json"
            if str(side) not in files:raise ValueError("missing ONS source metadata")
            metadata=json.loads(side.read_text())
        elif p.name=="usda_russia.csv":
            side=p.parent/"manifest.json"
            assert str(side) in files
            metadata=json.loads(side.read_text())
        elif p.suffix==".json" and (name.endswith("/result.json") or p.name=="manifest.json"):
            metadata=json.loads(p.read_text())
        batch=[];count=0
        for i,r in records(p):
            raw=canonical(r);count+=1
            period=next((str(r[k]) for k in ("period","period_as_published","month","date","marketing_year","event_period","interval_start","period_start","week","year") if r.get(k) is not None),"")
            metric=next((str(r[k]) for k in ("metric","code","indicator","target","measurement","grade","parameter","category") if r.get(k) is not None),"")
            unit=str(r.get("unit") or "")
            if p.name=="swiss_candidates.csv" and unit.endswith("_candidate"):unit=""
            # ONS archive currently omits explicit units. Never infer GBP millions.
            if metadata and p.parent.name.startswith("ons_") and p.suffix==".csv":metric=metadata.get("metadata",{}).get("Title",metric);unit=metadata.get("metadata",{}).get("Unit","")
            url=source_url(r,metadata)
            value=next((str(r[k]) for k in ("value","value_raw","rub_per_litre","value_usd","median_posted_price","yoy_pct") if r.get(k) is not None),"")
            if p.name=="usda_russia.csv":
                period=r["Market_Year"]+" marketing year"
                metric=r["Commodity_Description"]+" / "+r["Attribute_Description"]
                unit=r["Unit_Description"];value=r["Value"];url=metadata["url"]
            batch.append((name,i,digest,sha(raw.encode()),p.parts[1],period,metric,unit,value,url,"archive_only_not_admitted",raw))
            if len(batch)>=2000:
                db.executemany("INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",batch);batch=[]
        if batch:db.executemany("INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",batch)
        db.execute("INSERT INTO source_file VALUES (?,?,?,?)",[name,digest,count,canonical(metadata)])
        total+=count
    db.execute("COMMIT")
    assert db.execute("SELECT count(*) FROM evidence").fetchone()[0]==total
    assert db.execute("SELECT count(*) FROM evidence e LEFT JOIN source_file s ON e.path=s.path AND e.file_sha256=s.sha256 WHERE s.path IS NULL").fetchone()[0]==0
    db.execute("CREATE VIEW exact_payload_duplicates AS SELECT record_sha256,count(*) copies,count(DISTINCT path) files FROM evidence GROUP BY record_sha256 HAVING count(*)>1")
    db.execute("CREATE VIEW review_inbox AS SELECT * FROM evidence WHERE period<>'' AND metric<>'' AND value_raw<>''")
    db.execute("COPY evidence TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",[str(out/"evidence.parquet")])
    assert db.execute("SELECT count(*) FROM read_parquet(?)",[str(out/"evidence.parquet")]).fetchone()[0]==total
    counts=db.execute("SELECT family,count(*) FROM evidence GROUP BY family ORDER BY family").fetchall()
    duplicate_groups=db.execute("SELECT count(*) FROM exact_payload_duplicates").fetchone()[0]
    review=db.execute("SELECT count(*) FROM review_inbox").fetchone()[0]
    db.execute("""CREATE VIEW provenance_gaps AS SELECT path,count(*) AS records,
        count(*) FILTER(WHERE period='') AS missing_period,
        count(*) FILTER(WHERE metric='') AS missing_metric,
        count(*) FILTER(WHERE unit='') AS missing_unit,
        count(*) FILTER(WHERE value_raw='') AS missing_value,
        count(*) FILTER(WHERE source_url='') AS missing_url,
        count(*) FILTER(WHERE TRY_CAST(value_raw AS DOUBLE) IS NOT NULL AND isfinite(TRY_CAST(value_raw AS DOUBLE))) AS numeric_values
        FROM evidence GROUP BY path""")
    db.execute("COPY (SELECT * FROM provenance_gaps ORDER BY path) TO ? (HEADER, FORMAT CSV)",[str(out/"review_gaps.csv")])
    db.execute("""COPY (SELECT path,record_number,file_sha256,record_sha256,family,period,metric,unit,value_raw,source_url,
       CASE WHEN unit='' THEN 'unit_review' WHEN source_url='' THEN 'source_link_review' ELSE 'scope_and_independence_review' END AS next_review
       FROM review_inbox ORDER BY path,record_number) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)""",[str(out/"review_queue.parquet")])
    assert db.execute("SELECT count(*) FROM read_parquet(?)",[str(out/"review_queue.parquet")]).fetchone()[0]==review
    complete_metadata=db.execute("SELECT count(*) FROM review_inbox WHERE unit<>'' AND source_url<>''").fetchone()[0]
    db.close()
    summary={"input_sha256":key,"built_epoch":int(time.time()),"source_files":len(files),"archive_records":total,"family_counts":dict(counts),"exact_payload_duplicate_groups":duplicate_groups,"review_inbox_records":review,"review_records_with_explicit_unit_and_url":complete_metadata,"core_admissions":0,"scope":"Raw archive record index; overlapping frequencies, units, geographic scopes and editions remain distinct. Exact payload match is not semantic deduplication.","artifact_hashes":{name:sha((out/name).read_bytes()) for name in ("evidence.duckdb","evidence.parquet","review_queue.parquet","review_gaps.csv")}}
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    print(canonical(summary))
if __name__=="__main__":
    if sys.argv[1]=="selftest":selftest();print("metadata schema tests passed")
    elif sys.argv[1]=="plan":print(canonical(plan()))
    elif sys.argv[1]=="build":build(pathlib.Path(sys.argv[2]))
    else:raise ValueError("command")
