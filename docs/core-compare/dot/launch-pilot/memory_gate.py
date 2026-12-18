"""Disposable Git CAS journal, only for a local launch/report pilot."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import uuid
from zoneinfo import ZoneInfo

REF = "refs/dot/memory-pilot"
PLAN = "DOT-CORE-LAUNCH-04-SMOKE"
KINDS = {"automatic": "push", "manual": "workflow_dispatch"}

class Blocked(Exception):
    pass

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def git(repo, *args, data=None):
    p = subprocess.run(["git", "--git-dir", str(repo), *args], input=data,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise Blocked("git operation failed: " + args[0])
    return p.stdout

def head(repo):
    return git(repo, "rev-parse", "--verify", REF).decode().strip()

def read(repo, sha):
    return [json.loads(x) for x in git(repo, "cat-file", "blob", sha).splitlines()]

def add(repo, sha, rows, item):
    t = datetime.now(timezone.utc)
    item = dict(item, utc=t.isoformat(), kyiv=t.astimezone(ZoneInfo("Europe/Kyiv")).isoformat())
    data = b"".join(json.dumps(x, sort_keys=True).encode() + b"\n" for x in [*rows, item])
    new = git(repo, "hash-object", "-w", "--stdin", data=data).decode().strip()
    git(repo, "update-ref", REF, new, sha)
    return new

def init(repo):
    if repo.exists():
        raise Blocked("journal already exists")
    subprocess.run(["git", "init", "--bare", "-q", str(repo)], check=True)
    empty = git(repo, "hash-object", "-w", "--stdin", data=b"").decode().strip()
    git(repo, "update-ref", REF, empty, "0" * len(empty))

def start(repo, mode):
    h = head(repo)
    rows = read(repo, h)
    if any(x.get("mode") == mode for x in rows):
        raise Blocked("already reserved, look up the existing task")
    add(repo, h, rows, dict(plan=PLAN, mode=mode, event="reserved"))

def receipt(path, mode):
    raw = path.read_bytes()
    data = json.loads(raw)
    if (set(data) != {"intent", "event", "plan", "value"} or data["plan"] != PLAN
            or data["event"] != KINDS[mode] or data["value"] != 42
            or str(uuid.UUID(data["intent"])) != data["intent"]):
        raise Blocked("receipt is not bound to this test plan and entry")
    return dict(plan=PLAN, mode=mode, event="result", intent=data["intent"],
                sha256=digest(raw), value=data["value"])

def result(rows, mode):
    rs = [x for x in rows if x.get("mode") == mode]
    if not rs or rs[0]["event"] != "reserved" or len(rs) > 2:
        raise Blocked("missing or ambiguous reservation")
    if len(rs) == 1:
        return None
    if rs[1]["event"] != "result":
        raise Blocked("unexpected journal state")
    return rs[1]

def record(repo, expected, *, lose_ack=False):
    h = head(repo)
    rows = read(repo, h)
    hit = result(rows, expected["mode"])
    if not hit:
        add(repo, h, rows, expected)
        if lose_ack:
            return 75
    verify(repo, expected)
    return 0

def verify(repo, expected):
    h = head(repo)
    hit = result(read(repo, h), expected["mode"])
    if not hit or any(hit.get(k) != v for k, v in expected.items()) or head(repo) != h:
        raise Blocked("exact current journal result not verified")
    return h

def stale_test(repo):
    old = head(repo)
    rows = read(repo, old)
    current = add(repo, old, rows, {"event": "unrelated_test_entry"})
    try:
        add(repo, old, rows, {"event": "must_not_be_reachable"})
    except Blocked:
        if head(repo) != current or read(repo, current)[-1]["event"] != "unrelated_test_entry":
            raise Blocked("conflict lost current data")
    else:
        raise Blocked("stale write accepted")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("repo", type=Path)
    p.add_argument("op", choices=["init", "start", "record", "verify", "stale-test"])
    p.add_argument("--mode", choices=KINDS)
    p.add_argument("--receipt", type=Path)
    p.add_argument("--lose-ack", action="store_true")
    a = p.parse_args()
    try:
        if a.op == "init":
            init(a.repo)
        elif a.op == "stale-test":
            stale_test(a.repo)
        else:
            if not a.mode:
                raise Blocked("mode required")
            if a.op == "start":
                start(a.repo, a.mode)
            else:
                if not a.receipt:
                    raise Blocked("receipt required")
                proof = receipt(a.receipt, a.mode)
                if a.op == "record":
                    return record(a.repo, proof, lose_ack=a.lose_ack)
                print(verify(a.repo, proof))
    except (Blocked, OSError, ValueError, TypeError, subprocess.CalledProcessError) as e:
        print(f"JOURNAL BLOCKED: {e}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
