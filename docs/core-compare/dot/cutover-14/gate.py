"""Read-only pre-deployment intake. This tool cannot authorize or execute cutover."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from datetime import datetime, timezone

SHA = re.compile(r"[0-9a-f]{40}")
EXPECTED_WRITERS = ("android", "engie", "dot", "copilot", "gemini", "manual_external")


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def review(raw, expected_blob, window=None, *, now=None):
    reasons = []
    blob = git_blob(raw)
    if not SHA.fullmatch(expected_blob) or expected_blob != blob:
        reasons.append("snapshot_changed_or_unknown")
    data = json.loads(raw)
    plans = data.get("plans")
    if not isinstance(plans, dict) or not plans:
        reasons.append("invalid_plan_registry")
        plans = {}
    active = sorted(str(v.get("id") or k) if isinstance(v, dict) else k
                    for k, v in plans.items() if v is not None)
    if active:
        reasons.append("occupied_reservation_slots")
    if not isinstance(window, dict):
        reasons.append("writer_window_evidence_missing")
        window = {}
    if window.get("snapshot_blob") != blob:
        reasons.append("writer_window_not_bound_to_snapshot")
    if window.get("writers") != {k:"paused_or_read_only" for k in EXPECTED_WRITERS}:
        reasons.append("writer_inventory_or_acknowledgments_incomplete")
    now = now or datetime.now(timezone.utc)
    try:
        start, end = (datetime.fromisoformat(window[k]) for k in ("start", "end"))
        if not start <= now < end or (end-start).total_seconds() > 1800:
            reasons.append("writer_window_closed_or_too_long")
    except (KeyError, TypeError, ValueError):
        reasons.append("writer_window_time_invalid")
    if window.get("unresolved_intents") != []:
        reasons.append("unresolved_or_unverified_intents")
    if window.get("native_manual_proof") is not True or window.get("native_schedule_proof") is not True:
        reasons.append("native_event_evidence_missing")
    return {"verdict":"blocked" if reasons else "review_required", "reasons":reasons,
            "active_slots":active, "blob":blob, "authorizes_write":False}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("fixture", type=Path)
    p.add_argument("expected_blob")
    a = p.parse_args()
    result = review(a.fixture.read_bytes(), a.expected_blob)
    print(json.dumps(result, sort_keys=True))
    return 3 if result["verdict"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
