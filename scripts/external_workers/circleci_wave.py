"""CircleCI read-only parallel research wave, with exact snapshot and artifact checks."""
import hashlib
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dispatcher"))
import pipeline

SHARDS = 8

def require(ok, message):
    if not ok:
        raise ValueError(message)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def source_sha():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

def tasks():
    _, rows = pipeline.core()
    return sorted("audit_" + row["code"] for row in rows) + [
        "trade_candidates", "aux_diagnostics", "registry_audit"
    ]

def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def worker(index, out):
    require(0 <= index < SHARDS, "invalid shard")
    out.mkdir(parents=True, exist_ok=False)
    selected = tasks()[index::SHARDS]
    for task in selected:
        run = subprocess.run([sys.executable, str(ROOT / "scripts/dispatcher/pipeline.py"), task])
        folder = pathlib.Path("dispatch-output") / task
        require((folder / "manifest.json").is_file(), "missing manifest")
        m = json.loads((folder / "manifest.json").read_text())
        require(m["task"] == task and (run.returncode == 0 or m["status"] == "failed"), "task error")
        folder.rename(out / task)
    dump(out / "shard.json", {"shard": index, "source_sha": source_sha(),
         "tasks": selected, "core_admissions": 0})
    print(json.dumps({"shard": index, "tasks": selected}))

def collect(workspace, out):
    expected = tasks()
    results = []
    for index in range(SHARDS):
        folder = workspace / ("shard-" + str(index))
        meta = json.loads((folder / "shard.json").read_text())
        require(meta == {"shard": index, "source_sha": source_sha(),
                         "tasks": expected[index::SHARDS], "core_admissions": 0}, "shard mismatch")
        for task in meta["tasks"]:
            p = folder / task
            m = json.loads((p / "manifest.json").read_text())
            require(m["task"] == task and m.get("core_admissions", 0) == 0, "manifest mismatch")
            require(set(m["files"]) == {f.name for f in p.iterdir() if f.is_file() and f.name != "manifest.json"}, "file set mismatch")
            for name, digest in m["files"].items():
                require(pathlib.Path(name).name == name and sha(p / name) == digest, "hash mismatch")
            results.append(m)
    require(sorted(m["task"] for m in results) == sorted(expected), "task coverage mismatch")
    audits = [m for m in results if m["status"] == "audited"]
    require(len(audits) == 38 and sum(m["expected"] for m in audits) == 6230, "incomplete core audit")
    out.mkdir(parents=True, exist_ok=False)
    failed = [m["task"] for m in results if m["status"] == "failed"]
    summary = {"provider": "circleci", "source_sha": source_sha(), "shards": SHARDS,
               "tasks_planned": len(expected), "tasks_received": len(results),
               "failed_tasks": failed, "core_expected": 6230,
               "core_filled": sum(m["filled"] for m in audits),
               "core_confirmed": sum(m["confirmed"] for m in audits),
               "core_admissions": 0, "results": results,
               "scope": "Read-only local gap audits, partner trade candidates and diagnostics; no external source requests or canonical updates."}
    dump(out / "summary.json", summary)
    print(json.dumps({k:v for k,v in summary.items() if k != "results"}))
    require(not failed, "one or more research tasks failed")

if __name__ == "__main__":
    require(pathlib.Path.cwd() == ROOT, "run from repository root")
    if sys.argv[1] == "worker":
        worker(int(sys.argv[2]), pathlib.Path(sys.argv[3]).resolve())
    elif sys.argv[1] == "collect":
        collect(pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve())
    else:
        raise ValueError("unknown command")
