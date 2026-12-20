"""Candidate adapter for independent marker lanes; offline, not deployed."""
from classify_slot import classify, key_of

KINDS = {"ENGIE-WAKE", "DOT-WAKE"}

def classify_lane(kind, occurrence, authenticated, rate, history):
    if type(kind) is not str or kind not in KINDS:
        return "inconsistent_evidence"
    if authenticated is None:
        return "unknown_proof_hold"
    if type(authenticated) is not dict or set(authenticated) != {"kind", "occurrence"} or authenticated["kind"] != kind:
        return "inconsistent_evidence"
    if type(history) is not list or len(history) > 32:
        return "inconsistent_evidence"
    lane, seen = [], set()
    for item in history:
        if type(item) is not dict or set(item) != {"kind", "occurrence", "state"}:
            return "inconsistent_evidence"
        prior_kind = item["kind"]
        if type(prior_kind) is not str or prior_kind not in KINDS or item["state"] not in ("sent", "outcome_unknown"):
            return "inconsistent_evidence"
        try:
            key = (prior_kind, key_of(item["occurrence"]))
        except (ValueError, TypeError, OverflowError):
            return "inconsistent_evidence"
        if key in seen:
            return "inconsistent_evidence"
        seen.add(key)
        if prior_kind == kind:
            lane.append({"occurrence": item["occurrence"], "state": item["state"]})
    return classify({"scheduled": occurrence, "authenticated_occurrence": authenticated["occurrence"],
                     "rate_decision": rate, "prior_occurrences": lane})


if __name__ == "__main__":
    def slot(stamp):
        return {"schedule_id":"fixed-test-trigger", "scheduled_at":"2026-12-20T"+stamp+".000Z"}
    E, D = "ENGIE-WAKE", "DOT-WAKE"
    a, b, c = slot("20:00:00"), slot("20:10:00"), slot("20:02:00")
    def row(kind, occurrence, state="sent"):
        return {"kind":kind,"occurrence":occurrence,"state":state}
    def check(kind, occurrence, prior, expected, *, rate="allowed", proof=True):
        auth = {"kind":kind,"occurrence":occurrence} if proof is True else proof
        assert classify_lane(kind, occurrence, auth, rate, prior) == expected
    check(E,b,[row(E,a),row(D,c)],"distinct_slot_fixture_only")  # 22:10 replay
    check(E,slot("20:30:00"),[row(E,slot("20:20:00")),row(D,slot("20:22:00"))],"distinct_slot_fixture_only")
    check(E,b,[row(D,b)],"distinct_slot_fixture_only")
    check(D,b,[row(E,b)],"distinct_slot_fixture_only")
    check(E,b,[row(E,b)],"exact_duplicate")
    check(D,b,[row(D,b,"outcome_unknown")],"unknown_prior_hold")
    check(E,b,[row(D,c)],"legitimate_rate_cap",rate="capped")
    check(E,b,[],"unknown_rate_hold",rate="unknown")
    check(E,b,[],"unknown_proof_hold",proof=None)
    check(E,b,[],"inconsistent_evidence",proof={"kind":D,"occurrence":b})
    print("10/10 marker-lane regressions passed; no live authentication, sends, or deploy")
