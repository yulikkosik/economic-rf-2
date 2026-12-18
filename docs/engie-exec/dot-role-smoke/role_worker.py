"""One bounded Engie-role decision for #65; no model, command execution, or writes."""
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = "yulikkosik/economic-rf-2"
BRANCH = "refs/heads/dot/engie-role-smoke-02"
POLICY_COMMIT = "7ba9b2378c123830c1732c1baba69432fe2032df"
POLICY_BLOB = "e56873283fcdcb9fbe73cc6a73d0f77552a1c4c2"
EVIDENCE = {
    "run_id": 50282157512,
    "job_id": 155090895538,
    "job_name": "comex / dispatch",
    "observed_result": {
        "historical_mirror": "659389.362",
        "period": "2026-11",
        "original_duplicate": "blocked",
        "shadow_output": "verified",
        "canonical_unchanged": True,
        "new_canonical_cells": 0,
    },
}
TASK = {
    "task_id": "DOT-ENGIE-ROLE-SMOKE-02",
    "role": "engie",
    "action": "review_archival_dispatch",
    "evidence_run_id": EVIDENCE["run_id"],
    "evidence_job_id": EVIDENCE["job_id"],
    "scope": "read_only",
}


def canonical(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pairs(items):
    out = {}
    for key, val in items:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = val
    return out


def task(raw):
    if len(raw) > 2048:
        raise ValueError("oversized request")
    result = json.loads(raw, object_pairs_hook=pairs)
    # Canonical comparisons deliberately do not coerce booleans, strings or floats.
    if canonical(result) != canonical(TASK):
        raise ValueError("unallowlisted structured task")
    return result


def policy(file):
    with file.open("rb") as stream:
        raw = stream.read(128 * 1024 + 1)
    if len(raw) > 128 * 1024:
        raise ValueError("oversized policy")
    oid = hashlib.sha1(("blob %d\0" % len(raw)).encode() + raw).hexdigest()
    if oid != POLICY_BLOB:
        raise ValueError("policy blob did not match")
    body = raw.decode("utf-8")
    if ("Енжі — стратегія, координація та незалежне приймання" not in body
            or "Тимчасовий режим CORE-FIRST" not in body):
        raise ValueError("pinned policy lacks the fixed role markers")
    return raw


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check_native_job():
    path = f"https://api.github.com/repos/{REPO}/actions/jobs/{EVIDENCE['job_id']}"
    req = Request(path, headers={
        "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
        "Accept": "application/vnd.github+json",
    })
    with build_opener(NoRedirect()).open(req, timeout=15) as response:
        if response.status != 200:
            raise ValueError("evidence request was unsuccessful")
        raw = response.read(64 * 1024 + 1)
    if len(raw) > 64 * 1024:
        raise ValueError("oversized job evidence")
    job = json.loads(raw)
    if (job.get("id"), job.get("run_id"), job.get("name"), job.get("status"), job.get("conclusion")) != (
        EVIDENCE["job_id"], EVIDENCE["run_id"], EVIDENCE["job_name"], "completed", "success"
    ):
        raise ValueError("native evidence did not match the reviewed job")


def main():
    try:
        admitted = task(sys.stdin.buffer.read(2049))
        if (os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_REF"), os.environ.get("GITHUB_EVENT_NAME")) != (
            REPO, BRANCH, "push"
        ):
            raise ValueError("unallowlisted runner event")
        pinned = policy(Path("pinned-engie-policy/docs/chat-history/ENGIE.md"))
        check_native_job()
        observed = EVIDENCE["observed_result"]
        if not (observed["canonical_unchanged"] and observed["new_canonical_cells"] == 0
                and observed["original_duplicate"] == "blocked"
                and observed["shadow_output"] == "verified"):
            raise ValueError("inconsistent bounded evidence")
    except (OSError, ValueError, KeyError, TypeError):
        print('{"decision":"denied","writes":0}', file=sys.stderr)
        return 2
    result = {
        "task_id": admitted["task_id"],
        "task_sha256": sha(canonical(admitted)),
        "policy_commit": POLICY_COMMIT,
        "policy_sha256": sha(pinned),
        "evidence_run_id": EVIDENCE["run_id"],
        "evidence_job_id": EVIDENCE["job_id"],
        "reviewed_evidence_sha256": sha(canonical(EVIDENCE)),
        "role": "engie",
        "engine": "rule-only",
        "decision": "accept_isolated_evidence_keep_production_blocked",
        "next_step": "independent_acceptance_review",
        "new_canonical_cells": 0,
        "writes": 0,
    }
    print(canonical(result).decode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
