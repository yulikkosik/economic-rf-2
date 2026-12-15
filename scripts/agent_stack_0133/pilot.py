"""Read-only integration pilots; all derived assets remain outside canonical tables."""
import csv, hashlib, json, pathlib, sys, time, os
from collections import Counter
from decimal import Decimal
B=pathlib.Path("reports/block0051")
M=pathlib.Path("data/matrix256_0105/runs/49369497593-1")
OUT=pathlib.Path("pilot-output")
def dump(name,obj):
    OUT.mkdir(exist_ok=True)
    (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    with p.open(encoding="utf-8",newline="") as f:return list(csv.DictReader(f))
def plan():
    s=json.loads((B/"summary.json").read_text());r=json.loads(pathlib.Path("data/admission_queue/registry.json").read_text())
    gaps=read(B/"gaps.csv");missing=sum(int(x["missing"]) for x in gaps if x["layer"]=="catalog")
    assert s["catalog_expected"]-s["catalog_cells"]==missing
    assert len({x["id"] for x in r["approved"]+r["archive"]})==len(r["approved"]+r["archive"])
    ready=len(r["approved"])
    report={"filled":s["catalog_cells"],"missing":missing,"approved_packages":ready,"archived_decisions":len(r["archive"]),"next":"handoff_to_reviewed_admission_queue" if ready else "stop_wait_for_new_reviewed_evidence","max_waves":1,"remote_model_calls":0,"core_admissions":0,"priority_gaps":sorted([{"code":x["code"],"missing":int(x["missing"])} for x in gaps if x["layer"]=="catalog" and x["code"]!="WAGE_DUE"],key=lambda x:-x["missing"])[:10]}
    dump("dispatcher.json",report)
    print(json.dumps(report,ensure_ascii=False))
def parquet():
    import duckdb
    OUT.mkdir(exist_ok=True)
    db=duckdb.connect(":memory:");db.execute("SET threads=2")
    source=M/"monthly.csv.gz";s=json.loads((M/"summary.json").read_text());assert sha(source)==s["file_sha256"]["monthly.csv.gz"]
    t=time.perf_counter()
    db.execute("CREATE TABLE mirror AS SELECT * FROM read_csv_auto(?, all_varchar=true)",[str(source)])
    n=db.execute("SELECT count(*) FROM mirror").fetchone()[0]
    assert n==s["monthly_observations"]
    distinct=db.execute("SELECT count(*) FROM (SELECT DISTINCT reporter,partner,product,flow,indicator,period FROM mirror)").fetchone()[0]
    assert n==distinct
    target=OUT/"mirror_monthly.parquet"
    db.execute("COPY mirror TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",[str(target)])
    check=db.execute("SELECT count(*) FROM read_parquet(?)",[str(target)]).fetchone()[0]
    assert check==n
    for query in ["SELECT * FROM mirror EXCEPT ALL SELECT * FROM read_parquet(?)","SELECT * FROM read_parquet(?) EXCEPT ALL SELECT * FROM mirror"]:
        assert db.execute("SELECT count(*) FROM ("+query+")",[str(target)]).fetchone()[0]==0
    dump("parquet.json",{"status":"verified","rows":n,"csv_gzip_bytes":source.stat().st_size,"parquet_bytes":target.stat().st_size,"parquet_sha256":sha(target),"elapsed_seconds":round(time.perf_counter()-t,3),"duckdb":duckdb.__version__,"core_admissions":0,"scope":"auxiliary mirror data; no changes to values or units"})
def incremental():
    import dlt,duckdb
    OUT.mkdir(exist_ok=True)
    records=read(B/"lineage.csv");assert len({(r["code"],r["period"]) for r in records})==len(records)
    rows=[dict(x,seq=i) for i,x in enumerate(records,1)]
    db=OUT/"incremental.duckdb"
    pipe=dlt.pipeline(pipeline_name="engie_lineage_0133",destination=dlt.destinations.duckdb(credentials=str(db.resolve())),dataset_name="research",pipelines_dir=str((OUT/"state").resolve()))
    def load(data):
        @dlt.resource(name="observations",primary_key=["code","period"],write_disposition="merge")
        def observations(cursor=dlt.sources.incremental("seq",initial_value=0)):
            yield from data
        pipe.run(observations())
        with duckdb.connect(str(db),read_only=True) as con:
            return con.execute("SELECT count(*),count(DISTINCT (code,period)),max(seq) FROM research.observations").fetchone()
    cut=len(rows)//2
    a=load(rows[:cut]);b=load(rows[max(0,cut-10):]);c=load(rows)
    assert a==(cut,cut,cut) and b==c==(len(rows),len(rows),len(rows))
    with duckdb.connect(str(db),read_only=True) as con:
        result=con.execute("SELECT code,period,value,unit,source,status,snapshot_date,vintage_warning FROM research.observations ORDER BY seq").fetchall()
    fields=["code","period","value","unit","source","status","snapshot_date","vintage_warning"]
    assert result==[tuple(r[k] for k in fields) for r in records]
    dump("incremental.json",{"status":"verified","first_load":a[0],"second_load":b[0],"repeated_load":c[0],"duplicate_rows":0,"new_on_replay":c[0]-b[0],"dlt_version":dlt.__version__,"source_sha256":sha(B/"lineage.csv"),"core_admissions":0,"scope":"saved lineage snapshot; cursor is snapshot sequence, not source release date"})
if __name__=="__main__":{"plan":plan,"parquet":parquet,"incremental":incremental}[sys.argv[1]]()
