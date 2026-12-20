"""New offline clock regressions against the unchanged marker-lane classifier."""
from datetime import datetime, timedelta
from check_marker_lanes import classify_lane

E, D = "ENGIE-WAKE", "DOT-WAKE"


def occurrence(scheduled, trigger="clock-fixture"):
    return {"schedule_id": trigger, "scheduled_at": scheduled}


def history(kind, scheduled, state="sent"):
    return {"kind": kind, "occurrence": scheduled, "state": state}


def iso(d):
    return d.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def at(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


first = occurrence("2026-12-20T20:20:00.000Z")
next_ = occurrence("2026-12-20T20:30:00.000Z")
# Reconstruct the supplied 599.932s elapsed delta; these delivery clock values are
# illustrative fixture inputs, not a claim to possess native timestamps.
delivery_a = at("2026-12-20T20:20:03.100Z")
delivery_b = at("2026-12-20T20:30:03.032Z")
assert delivery_b - delivery_a == timedelta(milliseconds=599932)
assert at(next_["scheduled_at"]) - at(first["scheduled_at"]) == timedelta(seconds=600)
shared_arrival = at("2026-12-20T20:30:04.000Z")
first_envelope = {"occurrence": first, "delivered_at": iso(shared_arrival)}
next_envelope = {"occurrence": next_, "delivered_at": iso(shared_arrival)}
assert first_envelope["delivered_at"] == next_envelope["delivered_at"]
assert first_envelope["occurrence"] != next_envelope["occurrence"]
near_midnight = occurrence("2026-12-20T23:50:00.000Z")
after_midnight = occurrence("2026-12-21T00:00:00.000Z")
cases = []


def check(label, kind, current, prior, expected, rate="allowed", actual_proof=None):
    proof = {"kind": kind, "occurrence": current} if actual_proof is None else actual_proof
    actual = classify_lane(kind, current, proof, rate, prior)
    assert actual == expected, (label, actual, expected)
    cases.append(label)
    print("PASS", label)


check("599.932s measured-style delivery gap does not merge two 600s scheduled slots",
      E, next_, [history(E, first)], "distinct_slot_fixture_only")
# A later driver retry is still keyed by its original scheduled occurrence.
assert shared_arrival > delivery_b
check("old slot retried after the later slot arrived remains duplicate",
      E, first, [history(E, first), history(E, next_)], "exact_duplicate")
check("delivery clock substituted as authenticated schedule is inconsistent",
      E, next_, [], "inconsistent_evidence",
      actual_proof={"kind": E, "occurrence": occurrence(iso(delivery_b))})
check("same physical delivery time for two scheduled slots does not merge them",
      D, next_envelope["occurrence"], [history(D, first_envelope["occurrence"]), history(E, next_)],
      "distinct_slot_fixture_only")
check("unknown state in the other marker at the exact second slot does not poison this lane",
      E, next_, [history(D, next_, "outcome_unknown"), history(E, first)], "distinct_slot_fixture_only")
check("externally capped lane holds even across distinct verified adjacent slots",
      D, next_, [history(D, first), history(E, next_)], "legitimate_rate_cap", rate="capped")
check("unknown rate remains held even if same-marker duplicate is already proven",
      E, next_, [history(E, next_)], "unknown_rate_hold", rate="unknown")
check("epoch numeric timestamp is not silently coerced",
      E, occurrence(1797961800000), [], "inconsistent_evidence")
check("timezone-less fractional timestamp is not silently interpreted",
      D, occurrence("2026-12-20T20:30:00.000"), [], "inconsistent_evidence")
check("crossing UTC midnight separates adjacent slots with independent known proof",
      E, after_midnight, [history(E, near_midnight)], "distinct_slot_fixture_only")
assert len(cases)==10
print("10/10 new offline clock/dedup regressions; live rate, sends and deployment unverified")
