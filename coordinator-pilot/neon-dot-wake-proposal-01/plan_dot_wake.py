"""Offline DOT-WAKE proposal fixture. Never sends or authenticates its inputs."""
import json
import re
import sys


def exact(obj, fields):
    return type(obj) is dict and set(obj) == set(fields.split())


def token(value, pattern):
    return type(value) is str and re.fullmatch(pattern, value) is not None


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate field")
        out[key] = value
    return out


def plan(record):
    # These are typed *external* evidence dependencies, not facts proved by JSON.
    # A real authenticated transport must never accept untrusted caller assertions
    # as approval, exclusive claim, scheduler identity or quota decisions.
    if not exact(record, "task scheduler approval claim rate"):
        return None
    task, scheduler, approval, claim, rate = (
        record[key] for key in ("task", "scheduler", "approval", "claim", "rate"))
    if not exact(task, "id revision recipient scope status"):
        return None
    if not (token(task["id"], r"DOT-[A-Z0-9]{1,16}(?:-[A-Z0-9]{1,16}){0,4}")
            and len(task["id"]) <= 64
            and token(task["revision"], r"[a-f0-9]{40}") and task["revision"] != "0" * 40
            and task["recipient"] == "dot" and task["scope"] == "notify_approved_dot_task"
            and task["status"] == "ready"):
        return None
    if not exact(scheduler, "occurrence_id authenticated"):
        return None
    occurrence = scheduler["occurrence_id"]
    if scheduler["authenticated"] is not True or not token(occurrence, r"[A-Za-z0-9_-]{1,96}"):
        return None
    if not exact(approval, "id revision recipient scope independently_approved"):
        return None
    if (approval["independently_approved"] is not True
            or any(approval[key] != task[key] for key in ("id", "revision", "recipient", "scope"))):
        return None
    if not exact(claim, "id revision recipient scope occurrence_id claim_id durable state"):
        return None
    if (claim["durable"] is not True or claim["state"] != "newly_acquired"
            or claim["occurrence_id"] != occurrence
            or not token(claim["claim_id"], r"[A-Za-z0-9_-]{1,96}")
            or any(claim[key] != task[key] for key in ("id", "revision", "recipient", "scope"))):
        return None
    if not exact(rate, "recipient occurrence_id policy decision"):
        return None
    if rate != {"recipient": "dot", "occurrence_id": occurrence, "policy": "normal", "decision": "allowed"}:
        return None
    return {"repository": "yulikkosik/economic-rf-2", "pull_number": 63,
            "body": "DOT-WAKE " + task["id"]}


def main():
    try:
        raw = sys.stdin.buffer.read(4097)
        if not 0 < len(raw) <= 4096:
            raise ValueError("invalid input length")
        proposal = plan(json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
    except (OSError, ValueError, RecursionError):
        proposal = None
    report = {"classification": "refused" if proposal is None else "synthetic_proposal_only",
              "runtime_verified": False, "sent": False}
    if proposal is not None:
        report["proposal"] = proposal
    print(json.dumps(report, separators=(",", ":"), sort_keys=True))
    return 2 if proposal is None else 0


if __name__ == "__main__":
    raise SystemExit(main())
