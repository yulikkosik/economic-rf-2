"""Offline-only classification fixture; never sends, schedules or authorizes a wake."""
import argparse
from datetime import datetime, timezone
import json
import re
import sys


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate input field")
        result[key] = value
    return result


def key_of(occurrence):
    if type(occurrence) is not dict or set(occurrence) != {"schedule_id", "scheduled_at"}:
        raise ValueError("missing scheduler identity")
    schedule, stamp = occurrence["schedule_id"], occurrence["scheduled_at"]
    if (type(schedule) is not str or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", schedule)
            or type(stamp) is not str
            or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", stamp)):
        raise ValueError("invalid scheduler identity")
    instant = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    return (schedule, instant)


def classify(record):
    """The fixture's authentication/rate fields are external assumptions, not verified here."""
    try:
        if type(record) is not dict or set(record) != {
            "scheduled", "authenticated_occurrence", "rate_decision", "prior_occurrences"
        }:
            return "inconsistent_evidence"
        current = key_of(record["scheduled"])
        if record["authenticated_occurrence"] is None:
            return "unknown_proof_hold"
        if key_of(record["authenticated_occurrence"]) != current:
            return "inconsistent_evidence"
        rate = record["rate_decision"]
        if rate not in ("allowed", "capped", "unknown"):
            return "inconsistent_evidence"
        ledger = record["prior_occurrences"]
        if type(ledger) is not list or len(ledger) > 32:
            return "inconsistent_evidence"
        previous = {}
        for entry in ledger:
            if type(entry) is not dict or set(entry) != {"occurrence", "state"}:
                return "inconsistent_evidence"
            key = key_of(entry["occurrence"])
            state = entry["state"]
            if key in previous or state not in ("sent", "outcome_unknown"):
                return "inconsistent_evidence"
            previous[key] = state
        if rate == "unknown":
            return "unknown_rate_hold"
        if previous.get(current) == "outcome_unknown":
            return "unknown_prior_hold"
        if previous.get(current) == "sent":
            return "exact_duplicate"
        if rate == "capped":
            return "legitimate_rate_cap"
        return "distinct_slot_fixture_only"
    except (ValueError, TypeError, OverflowError):
        return "inconsistent_evidence"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(8193)
        if not 0 < len(raw) <= 8192:
            raise ValueError("invalid size")
        result = classify(json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
    except (ValueError, OSError, RecursionError):
        result = "inconsistent_evidence"
    print(json.dumps({"classification": result, "network_calls": 0, "launch_authorized": False}))
    return 2 if result == "inconsistent_evidence" else 0


if __name__ == "__main__":
    raise SystemExit(main())
