"""Archive evidence triage. No automatic admission; no reclassification of proxy data."""
GROUPS={"wages":["data/gemini/wage_arrears/*.csv","data/engie_shared/handoffs/*observations.csv"],"fuel":["data/price_research/runs/*/fuel_consolidated.csv"],"retail":["data/price_research/runs/*/retail/*.csv","data/price_research/verified_source_candidates_0083.csv"],"matched_prices":["data/price_match_0139/runs/*/matched/*.csv"],"appliances":["data/price_research/runs/*/appliances/*.csv"],"grain":["data/research_products/runs/*/agriculture_candidates.csv"],"energy":["data/raw/android0060/energy_observations.csv","data/firecrawl_economic/runs/*/candidates.csv"],"crea":["data/research_products/crea_2025_source_checked_20261215.json"],"lights":["data/bulk_expansion/runs/*/ntl*/data.csv","data/nightlight_range_0145/runs/*/summary.json"],"sanctions_eu":["data/bulk_ingest/runs/*/eu_fsf/program_counts.csv","data/eu_q3_0137/runs/*/*.json"],"sanctions_us":["data/bulk_ingest/runs/*/ofac/program_counts.csv"],"brazil":["data/brazil_fob_0124/runs/*/monthly.csv","data/brazil_december_0126/runs/*/monthly.csv"],"japan":["data/parallel_research_0103/japan_oct2026.csv"],"usa":["data/bulk_ingest/runs/*/census/data.csv"],"eu_trade":["data/bulk_expansion/runs/*/total/data.csv","data/bulk_ingest/runs/*/comext/data.csv"],"energy_trade":["data/bulk_expansion/runs/*/coal/data.csv","data/bulk_expansion/runs/*/crude/data.csv","data/bulk_expansion/runs/*/lng/data.csv","data/bulk_expansion/runs/*/pipe/data.csv","data/bulk_expansion/runs/*/refined/data.csv"],"industrial_trade":["data/bulk_v4/runs/*/aluminium/data.csv","data/bulk_v4/runs/*/articles_steel/data.csv","data/bulk_v4/runs/*/iron_steel/data.csv","data/bulk_v4/runs/*/electrical/data.csv","data/bulk_v4/runs/*/vehicles/data.csv"],"other_trade":["data/bulk_v4/runs/*/cereals/data.csv","data/bulk_v4/runs/*/fertilizer/data.csv","data/bulk_v4/runs/*/pharmaceuticals/data.csv","data/bulk_v4/runs/*/plastics/data.csv","data/bulk_v4/runs/*/wood/data.csv"],"climate":["data/external_research/runs/*/nasa_*/climate.csv"],"auxiliary":["data/automation/runs/*/auxiliary_panel.csv","data/bulk_v4/runs/*/auxiliary_panel.csv"]}
TARGETS={"wages":"WAGE_DUE","fuel":"PETROL_PRICE","retail":"FOOD_COST/RETAIL_REAL","matched_prices":"CPI_YOY","appliances":"CPI_YOY","grain":"GRAIN/CROP_AREA","energy":"OIL_OUTPUT/GAS_OUTPUT/REFINING","crea":"EXPORT auxiliary only","lights":"ACTIVITY_LIGHT","sanctions_eu":"SANCTION_ADD","sanctions_us":"SANCTION_ACTIVE","brazil":"EXPORT","japan":"EXPORT/IMPORT","usa":"EXPORT/IMPORT","eu_trade":"EXPORT/IMPORT","energy_trade":"EXPORT/IMPORT","industrial_trade":"EXPORT/IMPORT","other_trade":"EXPORT/IMPORT","climate":"GRAIN auxiliary only","auxiliary":"multiple"}
import csv,json,pathlib,hashlib,sys,re,os
from collections import Counter
from decimal import Decimal,InvalidOperation
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def profile(p):
    result={"path":str(p),"sha256":sha(p),"bytes":p.stat().st_size}
    if p.suffix==".json":
        data=json.loads(p.read_text());rows=data.get("rows") if isinstance(data,dict) else data
        result.update(json_top_keys=sorted(data) if isinstance(data,dict) else [],explicit_record_list=len(rows) if isinstance(rows,list) else None)
        return result
    with p.open(newline="",encoding="utf-8-sig") as f:
        reader=csv.DictReader(f);fields=reader.fieldnames
        assert fields and len(set(fields))==len(fields),str(p)
        numeric=Counter();nonempty=Counter();duplicate=0;seen=set();periods=set();n=0;malformed=0;examples=[]
        datecols=[k for k in fields if k.lower() in ("period","date","month","year","marketing_year","period_start","interval_start")]
        numcols=[k for k in fields if re.search(r"value|price|rub_per_litre|quantity|amount|revenue|_usd|_tonnes",k,re.I) or re.fullmatch(r"\d{4}-(?:Q[1-4]|\d{2})",k)]
        for row in reader:
            n+=1
            if None in row or any(v is None for v in row.values()):malformed+=1;continue
            rid=hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            if rid in seen:duplicate+=1
            seen.add(rid)
            for k in datecols:
                if row[k]:periods.add(row[k])
            for k in numcols:
                v=row[k]
                if v:
                    nonempty[k]+=1
                    try:
                        if Decimal(v).is_finite():numeric[k]+=1
                    except InvalidOperation:pass
            if len(examples)<3 and any(row.get(k) for k in numcols):
                examples.append({"csv_record_number":n,"record_sha256":rid,"period_fields":{k:row[k] for k in datecols},"source_fields":{k:row[k] for k in fields if k.lower() in ("source","source_url","classification","status","scope","limitations","unit","geography","metric","code","target")}})
        result.update(rows=n,duplicate_exact_rows=duplicate,malformed_rows=malformed,fields=fields,period_count=len(periods),period_min=min(periods) if periods else None,period_max=max(periods) if periods else None,numeric_fields=dict(numeric),nonempty_numeric_fields=dict(nonempty),sample_evidence_pointers=examples)
    return result
def main(task):
    assert task in GROUPS
    paths=sorted({p for pat in GROUPS[task] for p in pathlib.Path(".").glob(pat) if p.is_file()})
    assert paths,task
    results=[];errors=[]
    for p in paths:
        try:results.append(profile(p))
        except (OSError,ValueError,AssertionError,csv.Error) as e:errors.append({"path":str(p),"error":str(e)})
    out=pathlib.Path("triage-output");out.mkdir()
    report={"task":task,"target":TARGETS[task],"files":results,"errors":errors,"files_checked":len(results),"csv_rows_scanned":sum(x.get("rows",0) for x in results),"exact_duplicate_rows_within_files":sum(x.get("duplicate_exact_rows",0) for x in results),"core_admissions":0,"review_status":"requires source scope, vintage, unit and independence verification; existing records, not new observations"}
    (out/"result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!="files"},ensure_ascii=False))
    assert results
if __name__=="__main__":main(sys.argv[1])
