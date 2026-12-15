"""End-to-end synthetic test executed ONLY in a detached temporary worktree."""
import json, os, subprocess, tempfile
from pathlib import Path
import queue as q

def main():
    root=q.ROOT
    if os.environ.get("ENGIE_ISOLATED_TEST")!="1":
        raise RuntimeError("Only run in detached disposable worktree")
    # A detached checkout is an extra safety barrier; never write fixtures on a named branch.
    if subprocess.run(["git","symbolic-ref","-q","HEAD"],cwd=root,capture_output=True).returncode!=1:
        raise RuntimeError("Expected detached HEAD")
    reg=q.load(q.REG)
    cat=q.catalog(root);_,f=q.facts(root)
    existing=q.validate(root,reg,cat)
    available=sorted(c for c in q.ALLOWED if int(f[c]["filled"])==0 and not any(r["code"]==c for r in existing))
    if not available:
        print("No empty eligible code for isolated synthetic integration test")
        return
    code=available[0];c=cat[code]
    fixture=root/"synthetic_admission_test_NEVER_PUBLISH";fixture.mkdir()
    data=fixture/"observations.csv";data.write_text("period,value,zero_documented\n2021-01,10,false\n2021-02,20,false\n2021-03,30,false\n2021-04,9,false\n2022-01,7,false\n",encoding="utf-8")
    evidence=fixture/"evidence.txt";evidence.write_text("Synthetic test only; no economic evidence. NEVER PUBLISH.\n",encoding="utf-8")
    ref=lambda p:{"path":str(p.relative_to(root)),"sha256":q.sha(p)}
    p=fixture/"passport.json"
    p.write_text(json.dumps({"id":"isolated_synthetic_test","code":code,"frequency":"M","aggregation":"sum","meaning":c["meaning"],"unit":c["unit"],"geography":c["geography"],"catalog_sha256":q.sha(q.CAT),"status":q.STATUS,"strictly_confirmed":False,"source_url":"https://example.invalid/test","snapshot_date":"2026-12-15","review":{"decision":"approved_research_only","russian_official_inputs":"excluded_with_documented_provenance","definition_match":True,"complete_source_periods":True,"unit_verified":True,"reviewer":"synthetic test","method":"Synthetic testing of the gate and never a real source review.","limitations":"Synthetic test only; never publish."},"observations":ref(data),"evidence":[ref(evidence)]},ensure_ascii=False),encoding="utf-8")
    reg["approved"].append(ref(p));q.REG.write_text(json.dumps(reg,ensure_ascii=False),encoding="utf-8")
    plan=q.plan()
    ready=[r for r in plan["ready_cells"] if r["code"]==code]
    assert len(ready)==2 and {r["period"]:r["value"] for r in ready}=={"2021-Q1":"60","2022-01":"7"}
    before=fixture/"before.csv";before.write_bytes((q.BASE/"table1.csv").read_bytes())
    prior=q.load(q.BASE/"summary.json")
    subprocess.run(["node","reports/block0051/build_tables.mjs"],cwd=root,check=True,capture_output=True)
    subprocess.run(["node","reports/block0051/verify_tables.mjs"],cwd=root,check=True,capture_output=True)
    n=q.guard(before,q.BASE/"table1.csv",plan["ready_cells"],prior,q.load(q.BASE/"summary.json"))
    assert n==len(plan["ready_cells"]) and q.plan()["ready_cells"]==[]
    print("PASS: isolated end-to-end regeneration, exact delta, incomplete quarter and idempotence; synthetic data not published")
if __name__=="__main__":main()
