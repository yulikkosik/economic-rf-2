"""Synthetic fixtures only, using times visible in PR #63 as examples."""
import json
from pathlib import Path
import subprocess
import sys

SCRIPT = Path(__file__).with_name("classify_slot.py")


def occurrence(stamp, schedule="fixture-neon-wake63"):
    return {"schedule_id": schedule, "scheduled_at": "2026-12-20T" + stamp + ".000Z"}


first, second = occurrence("16:09:00"), occurrence("16:34:00")
nearby = occurrence("16:16:00")
prior = [{"occurrence": first, "state": "sent"}]


def evidence(current, rate="allowed", ledger=prior):
    return {"scheduled": current, "authenticated_occurrence": current, "rate_decision": rate,
            "prior_occurrences": ledger}


cases = [
    ("same scheduled occurrence retried", evidence(first), "exact_duplicate"),
    ("different genuine timestamps", evidence(second), "distinct_slot_fixture_only"),
    ("different slot under independently capped fixture", evidence(nearby, "capped"), "legitimate_rate_cap"),
    ("same timestamp in different schedule", evidence(occurrence("16:09:00", "other-schedule")),
     "distinct_slot_fixture_only"),
    ("authentication unknown", dict(evidence(second), authenticated_occurrence=None), "unknown_proof_hold"),
    ("rate unknown", evidence(second, "unknown"), "unknown_rate_hold"),
    ("prior outcome unknown", evidence(first, ledger=[{"occurrence": first, "state": "outcome_unknown"}]),
     "unknown_prior_hold"),
    ("authenticated identity belongs to a different occurrence",
     dict(evidence(second), authenticated_occurrence=first), "inconsistent_evidence"),
    ("receipt time cannot replace scheduled time",
     dict(evidence(second), scheduled={"schedule_id": "fixture-neon-wake63",
                                      "received_at": "2026-12-20T16:34:03.000Z"}), "inconsistent_evidence"),
    ("conflicting history", evidence(first, ledger=prior + [{"occurrence": first, "state": "outcome_unknown"}]),
     "inconsistent_evidence"),
]
for label, record, want in cases:
    p = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT)], input=json.dumps(record),
                       text=True, capture_output=True, timeout=5)
    assert p.returncode == (2 if want == "inconsistent_evidence" else 0) and not p.stderr, label
    assert json.loads(p.stdout) == {"classification": want, "network_calls": 0, "launch_authorized": False}, label
    print("PASS", label)
print(f"PASS {len(cases)} synthetic CLI checks; live cause remains unverified")
