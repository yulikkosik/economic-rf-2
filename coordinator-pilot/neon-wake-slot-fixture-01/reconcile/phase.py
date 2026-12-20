"""Offline phase adapter for exact prior receipt classifier; never sends or retries."""
from classify_receipt import classify

def transition(state, pinned, observation):
    stable = dict(state)
    result = "hold_unverified"
    if type(observation) is not dict or observation.get("expected") != pinned:
        return result, stable
    evidence = observation.get("evidence")
    if type(evidence) is not dict:
        return result, stable
    mode = evidence.get("mode")
    phase = state["phase"]
    verdict, oid = classify(observation)
    if phase == "sent":
        return ("already_sent_noop" if oid == state["comment_id"] else "hold_sent_unchanged"), stable
    if phase == "in_flight" and mode == "post_response":
        if verdict == "fixture_exact_post_response":
            return "accepted_sent_fixture", {"phase": "sent", "comment_id": oid}
        return "hold_unknown_outcome", {"phase": "outcome_unknown", "comment_id": None}
    if phase != "outcome_unknown" or mode != "get_reconciliation":
        return "hold_wrong_phase", stable
    if verdict == "fixture_exact_get_reconciliation":
        return "reconciled_sent_fixture", {"phase": "sent", "comment_id": oid}
    if verdict == "no_exact_match_hold":
        return "complete_absence_hold", stable
    if evidence.get("complete") is not True:
        return "truncated_lookup_hold", stable
    return "hold_unknown_outcome", stable
