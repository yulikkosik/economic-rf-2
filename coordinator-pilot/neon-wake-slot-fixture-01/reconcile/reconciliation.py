"""Offline durable wake CAS. Models the boundary but never makes a POST."""
from phase import transition

SCHEMA = """CREATE TABLE claims(
 claim_id TEXT PRIMARY KEY, generation INTEGER NOT NULL, owner TEXT NOT NULL, lease_id TEXT NOT NULL,
 invocation_id TEXT NOT NULL, revision TEXT NOT NULL, lease_until_ms INTEGER NOT NULL,
 version INTEGER NOT NULL, phase TEXT NOT NULL, comment_id INTEGER
)"""
FIELDS = ("claim_id","generation","owner","lease_id","invocation_id","revision","lease_until_ms","version","phase","comment_id")

def step(db, expected, principal, now_ms, action, pinned, response=None):
    if type(now_ms) is not int or set(expected) != set(FIELDS):
        return "bad_fixture_input"
    if any(type(expected[k]) is not int or expected[k] < 1
           for k in ("generation", "lease_until_ms", "version")):
        return "bad_fixture_input"
    if (pinned.get("claim_id"),pinned.get("generation"),pinned.get("revision")) != (
            expected["claim_id"],expected["generation"],expected["revision"]):
        return "wrong_approval_binding"
    if action in ("arm", "post_result"):
        if principal != ("writer", expected["owner"]) or now_ms >= expected["lease_until_ms"]:
            return "lease_or_writer_denied"
    elif action in ("park", "reconcile"):
        if principal != ("observer", "fixture-recovery"):
            return "recovery_principal_denied"
    else:
        return "bad_fixture_input"

    current = dict(phase=expected["phase"],comment_id=expected["comment_id"])
    if action == "arm":
        if current["phase"] != "claimed": return "hold_already_armed"
        decision, new = "armed_fixture_only", dict(phase="in_flight",comment_id=None)
    elif action == "park":
        if current["phase"] == "claimed": return "crash_before_arm_no_change"
        if current["phase"] != "in_flight": return "hold_no_change"
        decision, new = "parked_unknown_fixture", dict(phase="outcome_unknown",comment_id=None)
    else:
        if (type(response) is not dict or set(response) != {"invocation_id", "observation"}
                or response["invocation_id"] != expected["invocation_id"]):
            return "wrong_invocation"
        evidence=response["observation"]
        if type(evidence) is not dict or evidence.get("expected") != pinned:
            return "wrong_response_binding"
        packet=evidence.get("evidence")
        if type(packet) is not dict: return "wrong_response_binding"
        mode=packet.get("mode")
        if (action, mode) not in (("post_result","post_response"),("reconcile","get_reconciliation")):
            return "wrong_response_mode"
        decision,new=transition(current,pinned,evidence)
        if new==current: return decision

    # One write, with every receipt/lease/revision discriminator and state
    # compared again inside the DB. A lost/ambiguous result never re-arms.
    where = " AND ".join(k + " IS ?" for k in FIELDS)
    row = db.execute("UPDATE claims SET phase=?,comment_id=?,version=version+1 WHERE "+where,
                     (new["phase"],new["comment_id"],*(expected[k] for k in FIELDS)))
    return decision if row.rowcount == 1 else "cas_refused_stale_snapshot"
