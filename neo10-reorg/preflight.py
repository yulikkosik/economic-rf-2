"""Source-candidate gate. This program never deploys, sends commands or changes cloud state."""
from __future__ import annotations
import hashlib, json, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent
TRUSTED_VERSION = "NEO10-RULES-20261224-2341-R01"
TRUSTED_SHA256 = "810667eec9404d2a4383658fa8b12c41677c90c37d186e21e7ba09d2dd4f1cef"

def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def verify_rules():
    rule_bytes = (ROOT / "rules.txt").read_bytes()
    manifest = json.loads((ROOT / "rules-manifest.json").read_text(encoding="utf8"))
    check = hashlib.sha256(rule_bytes).hexdigest()
    if not (manifest["version"] == TRUSTED_VERSION and manifest["sha256"] == TRUSTED_SHA256 == check):
        raise ValueError("Canonical rule pin mismatch; effects must remain blocked")
    if re.findall(r"^Правило №(\d+)\.", rule_bytes.decode("utf8"), re.M) != [str(n) for n in range(1,16)]:
        raise ValueError("Rule inventory mismatch")
    return check

def main():
    result={"candidate_only":True, "rule_version":TRUSTED_VERSION,
        "rules_sha256":None, "tests":[], "source_hashes":{},
        "deploy_authorized":False, "release_status":"HOLD_DEPLOYMENT",
        "required_external_evidence":[
            "exact deployment 169 source and complete rollback bundle with independently verified hashes",
            "exact current NeoIn /wake handler and receiver plus behavioral parity",
            "authorized, quota-confirmed provider and worker adapters and actual receiving/acceptance receipts",
            "authoritative durable shared store and concurrency CAS across Neon instances, not local SQLite",
            "authenticated scheduled trigger and isolated functional trials including actual permitted restart",
            "independent approval by reviewer distinct from implementer, bound to exact release hash",
        ]}
    try:
        result["rules_sha256"]=verify_rules()
    except Exception as e:
        result["rule_error"]=str(e)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 1
    for p in sorted(ROOT.iterdir()):
        if p.is_file() and p.suffix in {".py",".mjs",".txt",".json",".md"}:
            result["source_hashes"][p.name]=digest(p)
    commands=[
      ("implementation", [sys.executable, "-m", "unittest", "test_engine.py"]),
      ("registry-independent", [sys.executable, "qa_registry_test.py"]),
      ("engine-independent", [sys.executable, "qa_engine_test.py"]),
      ("neon-diagnosis", ["node", "--test", "test-neon-diagnosis.mjs"]),
      ("neon-independent", ["node", "--test", "qa_neon_diagnosis.test.mjs"]),
    ]
    for name,cmd in commands:
        try:
            proc=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,timeout=120)
            result["tests"].append({"suite":name,"exit_code":proc.returncode,
                          "output":(proc.stdout+proc.stderr)[-20000:]})
        except Exception as e:
            result["tests"].append({"suite":name,"exit_code":None,"error":str(e)})
    passed=all(t.get("exit_code")==0 for t in result["tests"])
    result["local_gate"]="PASS_LOCAL_ONLY" if passed else "FAIL_LOCAL"
    print(json.dumps(result,ensure_ascii=False,indent=2))
    # A local pass cannot authorize deployment. Integration/QA evidence must be verified separately.
    return 2 if passed else 1

if __name__=="__main__":
    raise SystemExit(main())
