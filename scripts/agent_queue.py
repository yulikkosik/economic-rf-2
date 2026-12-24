"""One bounded tick. Only a successful fast-forward push grants a lease."""
import argparse
import copy
import hashlib
import json
import re
import secrets
import subprocess
import time
from pathlib import Path

QUEUE = Path("ops/agent-queue.json")
V7 = Path("docs/chat-history/reservations-v7.json")
BASE = "engie-chat-sync"
REPO = "yulikkosik/economic-rf-2"
GUIDE = "docs/agent-queue.md"
STATES = {"queued", "leased", "awaiting_human_launch", "done", "failed"}


def require(ok):
    if not ok:
        raise ValueError("invalid queue or transition")


def smoke():
    return dict(id="43-smoke", owner="github-actions", priority=1, status="queued",
                files=[GUIDE], acceptance_tests=["queue-guide"], prerequisites=[],
                attempts=0, lease=None, pr=None, run_url=None, outcome=None,
                confirmed_new_cells=0)


def spec(t):
    fields = ("id", "owner", "files", "acceptance_tests", "prerequisites")
    return hashlib.sha256(json.dumps([t[k] for k in fields]).encode()).hexdigest()


def validate(db):
    require(db["version"] == 1 and len(db["tasks"]) <= 100)
    ids = set()
    for t in db["tasks"]:
        require(re.fullmatch(r"[a-z0-9_-]{1,64}", t["id"]) and t["id"] not in ids)
        ids.add(t["id"])
        require(t["owner"] in {"astra", "copilot", "github-actions", "engie"})
        require(t["status"] in STATES and type(t["priority"]) is int)
        require(type(t["attempts"]) is int and 0 <= t["attempts"] <= 3)
        require(t["confirmed_new_cells"] == 0)  # no admission authority
        require(isinstance(t["files"], list) and t["files"])
        for f in t["files"]:
            require(re.fullmatch(r"[a-zA-Z0-9_.-]+(/[a-zA-Z0-9_.-]+)*", f)
                    and not {".", ".."} & set(f.split("/")))
        require(isinstance(t["acceptance_tests"], list) and t["acceptance_tests"])
        require(isinstance(t["prerequisites"], list))
        require({"pr", "run_url", "outcome"} <= t.keys())
        if t["status"] == "leased":
            require(t["lease"]["spec"] == spec(t))
            require(t["lease"]["token"] and isinstance(t["lease"]["expiry"], int))
        else:
            require(t["lease"] is None)
        if t["owner"] == "github-actions":
            require(t["acceptance_tests"] == ["queue-guide"] and t["files"] == [GUIDE])
    require(sum(t["status"] == "leased" for t in db["tasks"]) <= 1)
    for t in db["tasks"]:
        require(set(t["prerequisites"]) <= ids - {t["id"]})


    remaining = {t["id"]: set(t["prerequisites"]) for t in db["tasks"]}
    while remaining:
        ready = [i for i, deps in remaining.items() if deps.isdisjoint(remaining)]
        require(ready)
        for i in ready:
            del remaining[i]


def record(db, t, status, now, outcome):
    t.update(status=status, outcome=outcome)
    db["events"].append(dict(id=t["id"], status=status, at=now, outcome=outcome,
                             attempt=t["attempts"], run_url=t["run_url"]))


def paths_overlap(left, right):
    return left == right or left.startswith(right + "/") or right.startswith(left + "/")


def reserve(db, now, blocked, run, requested=None):
    validate(db)
    for t in db["tasks"]:
        if t["status"] == "leased":
            if t["lease"]["expiry"] > now:
                return
            t["lease"] = None
            record(db, t, "failed" if t["attempts"] >= 3 else "queued", now, "expired")
    done = {t["id"] for t in db["tasks"] if t["status"] == "done"}
    for t in sorted(db["tasks"], key=lambda x: (x["priority"], x["id"])):
        if t["status"] not in {"queued", "awaiting_human_launch"}:
            continue
        if not set(t["prerequisites"]) <= done:
            continue
        if any(paths_overlap(path, other) for path in t["files"] for other in blocked):
            continue
        if requested and requested != t["id"]:
            continue
        if t["owner"] != "github-actions" and not requested:
            if t["status"] == "queued":
                record(db, t, "awaiting_human_launch", now, "Start owner manually, then claim by ID")
            continue
        if requested:
            require(t["owner"] != "github-actions")
        require(t["attempts"] < 3)
        t["attempts"] += 1
        t["run_url"] = run
        t["lease"] = dict(spec=spec(t), token=secrets.token_hex(16), expiry=now + (3600 if requested else 300))
        record(db, t, "leased", now, "reserved")
        return t


def finish(db, ident, token, now, passed):
    validate(db)
    t = next(x for x in db["tasks"] if x["id"] == ident)
    require(t["status"] == "leased" and t["lease"]["token"] == token
            and now < t["lease"]["expiry"])
    t["lease"] = None
    record(db, t, "done" if passed else "failed", now, "passed" if passed else "failed")


def command(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=15).stdout.strip()


def api(path):
    for delay in (1, 2, None):
        try:
            return json.loads(command("gh", "api", "repos/" + REPO + path))
        except (subprocess.SubprocessError, ValueError):
            if delay is None:
                raise RuntimeError("GitHub unavailable") from None
            time.sleep(delay)


def conflicts():
    prs = api("/pulls?state=open&per_page=100")
    require(len(prs) <= 15)
    files = set()
    for pr in prs:
        number = pr["number"]
        rows = api(f"/pulls/{number}/files?per_page=100")
        require(0 < len(rows) < 100)
        for row in rows:
            files.add(row["filename"])
            if "previous_filename" in row:
                files.add(row["previous_filename"])
    return files


def publish(db):
    validate(db)
    QUEUE.write_text(json.dumps(db, indent=2, ensure_ascii=False) + "\n")
    command("git", "commit", "-m", "Update agent queue", "--only", str(QUEUE))
    # Never force or rebase a losing claim. A later tick starts from a fresh checkout.
    command("git", "push", "origin", "HEAD:refs/heads/" + BASE)


def tick(run, requested=None, complete=None, demo=False, failed=False):
    db = json.loads(QUEUE.read_text())
    validate(db)
    if demo:
        db = dict(version=1, tasks=[smoke()], events=[])
    before = copy.deepcopy(db)
    if complete:
        require(any(t["id"] == requested and t["owner"] != "github-actions" for t in db["tasks"]))
        finish(db, requested, complete, int(time.time()), not failed)
        publish(db)
        return
    plans = json.loads(V7.read_text())["plans"]
    for owner in ("android", "astra"):
        if plans[owner] and not plans[owner]["status"].startswith("ПРИЗУПИНЕНО"):
            raise RuntimeError("V7 plan requires coordination")
    blocked = conflicts()
    if demo:
        # Read-only check of the guide introduced by this PR, in a disposable clone.
        blocked.discard(GUIDE)
    t = reserve(db, int(time.time()), blocked, run, requested)
    if requested and not t:
        raise RuntimeError("claim unavailable, do not start")
    if db != before:
        publish(db)
    if t and not requested:
        passed = "awaiting_human_launch" in Path(GUIDE).read_text()
        finish(db, t["id"], t["lease"]["token"], int(time.time()), passed)
        publish(db)
        require(passed)
    if demo:
        require(any(x["id"] == "43-smoke" and x["status"] == "done" for x in db["tasks"]))
    print(json.dumps([(x["id"], x["status"]) for x in db["tasks"]]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run")
    parser.add_argument("--claim")
    parser.add_argument("--complete")
    parser.add_argument("--failed", action="store_true")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    require(not command("git", "status", "--porcelain"))
    remote = command("git", "remote", "get-url", "--push", "origin")
    if args.demo:
        require(Path(remote).is_absolute() and Path(remote).is_dir() and not args.claim and not args.complete)
    else:
        require(remote.removesuffix(".git") == "https://github.com/" + REPO)
        require(command("git", "rev-parse", "HEAD") ==
                command("git", "ls-remote", "origin", "refs/heads/" + BASE).split()[0])
    require(not args.failed or args.complete)
    require(args.complete or (args.run and re.fullmatch(
        "https://github[.]com/" + REPO + r"/(actions/runs|pull|issues)/[0-9]+", args.run)))
    tick(args.run, args.claim, args.complete, args.demo, args.failed)
