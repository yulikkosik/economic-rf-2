#!/usr/bin/env python3
"""Read-only preview for one reviewed V7 snapshot; does not authorize a cutover.

Usage: python3 v7_hold_preview.py --task-id ID --scope KEY < reservations-v7.json
Exit 0: snapshot recognized, informational output only. Exit 2: no assessment.
Reviewers must supply the actual reviewed scope, not infer it from this tool.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import re
import sys


PIN = "f49f74d562c73fae3093cc282361707e96d46f1978976dd1119b571ce62b0e50"
LIMIT = 64 * 1024
SCOPE = "SANCTION_ADD"


def preview(raw, task_id, scope):
    if len(raw) > LIMIT or sha256(raw).hexdigest() != PIN:
        raise ValueError("snapshot_mismatch")
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,63}", task_id):
        raise ValueError("invalid_task_id")
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,63}", scope):
        raise ValueError("invalid_scope")
    root = json.loads(raw)
    active = root["plans"]["android"]
    paused = active["paused_plan"]
    if (active["id"], active["status"], paused["id"], paused["status"]) != (
        "ANDROID-0156", "ПРАЦЮЄ", "ANDROID-0063", "ПРИЗУПИНЕНО / ЧАСТКОВО"
    ) or not re.search(r"\bSANCTION_ADD\b", active["scope"]):
        raise ValueError("unexpected_reservation")
    if task_id in {active["id"], paused["id"]}:
        decision = "hold_reserved_id"
    elif scope == SCOPE:
        decision = "hold_reserved_scope"
    else:
        decision = "not_assessed"
    return dict(
        decision=decision,
        retained_ids=[active["id"], paused["id"]],
        snapshot_sha256=PIN,
        write_authorized=False,
        dispatch_authorized=False,
    )


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--task-id", required=True)
    p.add_argument("--scope", required=True)
    args = p.parse_args()
    try:
        result = preview(sys.stdin.buffer.read(LIMIT + 1), args.task_id, args.scope)
    except (ValueError, KeyError, TypeError, UnicodeError) as e:
        message = e.args[0] if e.args and e.args[0] in {
            "snapshot_mismatch", "invalid_task_id", "invalid_scope", "unexpected_reservation"
        } else "invalid_snapshot"
        print(json.dumps(dict(decision=message, write_authorized=False, dispatch_authorized=False)))
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
