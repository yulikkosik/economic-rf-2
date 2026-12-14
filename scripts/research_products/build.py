"""Produce research-only agricultural candidates and a compact project status report."""
import csv,hashlib,json,os,pathlib,math
from collections import defaultdict
R=pathlib.Path(".")
def need(c,m):
    if not c:raise ValueError(m)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    with p.open(newline="",encoding="utf-8-sig") as f:return list(csv.DictReader(f))
def write(p,h,rows):
    with p.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(h);w.writerows(rows)
def main():
    root=R/"data/dispatcher/runs"
    eligible=[p for p in root.iterdir() if (p/"source_usda/usda_russia.csv").is_file() and (p/"summary.json").is_file()]
    source=max(eligible,key=lambda p:tuple(map(int,p.name.split("-"))))
    manifest=json.loads((source/"source_usda/manifest.json").read_text())
    p=source/"source_usda/usda_russia.csv";need(digest(p)==manifest["files"][p.name],"USDA subset hash")
    rows=read(p);need(len(rows)==manifest["rows"],"USDA rows")
    cereals={"wheat","barley","corn","oats","rye","sorghum","millet","mixed grain","rice, milled"}
    chosen=[];keys=set();coverage=defaultdict(set);duplicates=0
    for r in rows:
        commodity=r["Commodity_Description"].strip().lower();attribute=r["Attribute_Description"].strip().lower()
        if commodity not in cereals or attribute not in ("production","area harvested"):continue
        value=float(r["Value"]);need(math.isfinite(value) and value>=0,"invalid USDA value")
        key=tuple(r[k] for k in ("Commodity_Code","Country_Code","Market_Year","Calendar_Year","Month","Attribute_ID","Unit_ID","Value"))
        if key in keys:duplicates+=1;continue
        keys.add(key);coverage[(commodity,attribute,r["Unit_Description"])].add(r["Market_Year"])
        target="GRAIN_candidate_component" if attribute=="production" else "CROP_AREA_harvested_proxy" if commodity=="wheat" else "agriculture_auxiliary"
        chosen.append((target,r["Commodity_Description"],r["Attribute_Description"],r["Market_Year"],r["Calendar_Year"],r["Month"],r["Unit_Description"],r["Value"],manifest["sha256"],"marketing year; harvested area not sown area; verify independence"))
    need(chosen,"empty agricultural candidates")
    run=os.environ["GITHUB_RUN_ID"];attempt=os.environ["GITHUB_RUN_ATTEMPT"]
    need(run.isdigit() and attempt.isdigit(),"run")
    out=R/"data/research_products/runs"/f"{run}-{attempt}";out.mkdir(parents=True)
    write(out/"agriculture_candidates.csv",["target","commodity","attribute","marketing_year","release_year","release_month","unit","value","archive_sha256","limitations"],chosen)
    write(out/"agriculture_coverage.csv",["commodity","attribute","unit","years","first","last"],[(c,a,u,len(y),min(y),max(y)) for (c,a,u),y in sorted(coverage.items())])
    gap=read(source/"gap_priority.csv")
    trade=read(source/"trade_candidates/core_trade_candidates.csv")
    summary={"dispatcher_snapshot":source.name,"agricultural_input_rows":len(rows),"agricultural_candidate_rows":len(chosen),"agricultural_candidate_series":len(coverage),"exact_duplicates_removed":duplicates,"trade_candidate_rows":len(trade),"core_expected":sum(int(x["expected"]) for x in gap),"core_research_filled":sum(int(x["filled"]) for x in gap),"core_confirmed":sum(int(x["confirmed"]) for x in gap),"new_core_admissions":0,"limitations":"No sum across grain types or marketing-year conversion; no area-sown equivalence; no national trade totals."}
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    lines=["# Економіка РФ 2.0 — автоматичний стан","",f"Основна база: {summary['core_research_filled']}/{summary['core_expected']} дослідницьких; незалежно підтверджених: {summary['core_confirmed']}.",f"Кандидати аграрних записів: {len(chosen)}; торговельних: {len(trade)}.","","| Показник | Заповнено | Не вистачає |","|---|---:|---:|"]
    for x in gap:lines.append(f"| {x['code']} | {x['filled']} | {x['missing']} |")
    lines+=["","Дослідницькі кандидати не зараховано до основної бази. Вихідні визначення незмінні."]
    (out/"STATUS.md").write_text("\n".join(lines)+"\n")
    print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__":main()
