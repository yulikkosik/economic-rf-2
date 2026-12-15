"""Read-only static syntax and canonical consistency audit, without regenerating forecasts."""
import ast,csv,hashlib,json,pathlib,re,subprocess
R=pathlib.Path(".")
files=[pathlib.Path(p) for p in subprocess.check_output(["git","ls-files"],text=True).splitlines()]
errors=[];counts={}
for suffix in (".py",".mjs"):
    paths=[p for p in files if p.suffix==suffix and not p.parts[0]=="data"]
    counts[suffix]=len(paths)
    for p in paths:
        try:
            if suffix==".py":ast.parse(p.read_text(encoding="utf-8-sig"),filename=str(p))
            else:
                r=subprocess.run(["node","--check",str(p)],capture_output=True,text=True,timeout=15)
                if r.returncode:raise ValueError(r.stderr[:1000])
        except Exception as e:errors.append({"path":str(p),"error":str(e)[:1000]})
# Verify exact canonical hashes against current human-readable manifest.
status=(R/"docs/chat-history/ENGIE-STATUS.md").read_text()
hashes=re.findall(r"\|\s*\[([^\]]+)\]\(\.\./\.\./reports/block0051/[^)]+\)\s*\|\s*"+chr(96)+r"([a-f0-9]{64})"+chr(96),status)
for name,h in hashes:
    p=R/"reports/block0051"/name
    if hashlib.sha256(p.read_bytes()).hexdigest()!=h:errors.append({"path":str(p),"error":"status hash mismatch"})
with (R/"reports/block0051/table1.csv").open(newline="",encoding="utf-8") as f:rows=list(csv.DictReader(f))
summary={"expected":sum(int(x["expected"]) for x in rows),"filled":sum(int(x["filled"]) for x in rows),"confirmed":sum(int(x["confirmed"]) for x in rows)}
for r in rows:
    count=sum(bool(v) for k,v in r.items() if re.fullmatch(r"\d{4}-(?:Q[1-4]|\d{2})",k))
    if count!=int(r["filled"]):errors.append({"path":"table1.csv","error":r["code"]+" filled count mismatch"})
assert len(rows)==38 and len({x["code"] for x in rows})==38
r=subprocess.run(["node","reports/block0051/verify_tables.mjs"],capture_output=True,text=True,timeout=120)
if r.returncode:errors.append({"path":"verify_tables.mjs","error":r.stderr[:3000]})
else:
    try:verification=json.loads(r.stdout)
    except ValueError:verification={"output":r.stdout[:3000]}
    if verification.get("all_passed") is False:errors.append({"path":"verify_tables.mjs","error":"verification not passed"})
    summary["verification"]=verification
out=R/"audit-output";out.mkdir(exist_ok=True)
result={"syntax_files":counts,"canonical_hashes_checked":len(hashes),"canonical":summary,"errors":errors,"scope":"Python/JavaScript syntax and canonical consistency. Not full behavioral, security or upstream independence audit."}
(out/"summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n");print(json.dumps(result,ensure_ascii=False))
if errors:raise SystemExit(1)
