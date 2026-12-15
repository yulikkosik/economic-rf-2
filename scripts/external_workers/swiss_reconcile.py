"""Swiss bilateral trade: reconcile publisher periods, preserve scope, never admit to core."""
import collections,csv,decimal,hashlib,json,pathlib,sys
D=decimal.Decimal
BASE=pathlib.Path("data/external_workers/shared_queue/swiss_candidates.csv")
def main(out):
    out.mkdir(parents=True,exist_ok=False)
    raw=BASE.read_bytes()
    rows=list(csv.DictReader(raw.decode("utf-8").splitlines()))
    groups=collections.defaultdict(dict)
    for r in rows:
        assert r["review_status"]=="candidate_only" and r["frequency"] in ("M","Q")
        y=int(r["period"][:4]);k=(r["metric"],y,r["publication_update"])
        assert r["period"] not in groups[k]
        groups[k][r["period"]]=r
    findings=[];eligible=[];excluded=[]
    for (metric,y,vintage),g in sorted(groups.items()):
        for q in range(1,5):
            qp=f"{y}-Q{q}";months=[f"{y}-{m:02d}" for m in range(q*3-2,q*3+1)]
            if qp not in g:continue
            qr=g[qp];ms=[g[m] for m in months if m in g]
            diff=None if len(ms)!=3 else D(qr["value"])-sum(D(m["value"]) for m in ms)
            status="missing_month" if diff is None else ("exact" if diff==0 else "rounding_within_2" if abs(diff)<=2 else "mismatch")
            findings.append({"metric":metric,"quarter":qp,"vintage":vintage,"monthly_count":len(ms),"difference":str(diff) if diff is not None else None,"status":status})
            if y<1997 or status not in ("exact","rounding_within_2"):
                excluded.extend([dict(r,reason="outside_documented_coverage" if y<1997 else status) for r in [qr]+ms]);continue
            for r in [qr]+ms:
                eligible.append(dict(r,methodology_status="partner_series_reconciled_not_national_total"))
    fields=list(rows[0])+["methodology_status"]
    with (out/"reconciled_candidates.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(eligible)
    counts=collections.Counter(f["status"] for f in findings)
    result={"input_sha256":hashlib.sha256(raw).hexdigest(),"input_rows":len(rows),"reconciled_rows":len(eligible),"excluded_rows":len(excluded),"unpaired_rows":len(rows)-len(eligible)-len(excluded),"quarters_checked":len(findings),"quarter_results":dict(counts),"outside_documented_coverage":sum(int(r["period"][:4])<1997 for r in rows),"scope":"Swiss business cycle total (Total 1); excludes specified valuables. CHF unit candidate pending field-level schema check; no national Russian trade claim.","references":["https://opendata.swiss/en/dataset/waren-aussenhandel-saisonbereinigte-daten-nach-landern","https://www.bazg.admin.ch/en/swiss-foreign-trade-statistics-methods-calculations","https://www.bazg.admin.ch/en/swiss-foreign-trade-statistics-faq"],"core_admissions":0}
    assert result["unpaired_rows"]>=0
    (out/"summary.json").write_text(json.dumps(result,indent=2)+"\n")
    (out/"quarter_checks.json").write_text(json.dumps(findings,indent=2)+"\n")
    print(json.dumps(result))
if __name__=="__main__":main(pathlib.Path(sys.argv[1]))
