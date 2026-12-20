"""Bind offline 04 receipts to 05 GitHub metadata and 07 checkout as one pair."""
from hashlib import sha256
from adapt_probe_evidence import adapt, PROOF
from checkout_evidence import verify_pair, hex_exact
from validate_actions_metadata import validate as verify_actions

ROLES = ("writer", "verifier")

def bind_pair(gh, pins, checkouts, snippets, sidecars, digest_pins, target, used):
    denied = {"accepted": False, "runtime_verified": False}
    if type(used) is not set:
        return denied
    try:
        good = verify_actions(gh)
        for obj in (pins, snippets, sidecars, digest_pins):
            if type(obj) is not dict or set(obj) != set(ROLES):
                return denied
        draft = used.copy()
        if not verify_pair(pins, checkouts, draft)["accepted"]:
            return denied
        by_role = {x["role"]: x for x in checkouts}
        pairs = {}
        verifier_writer = None
        for role in ROLES:
            job, checkout, side, snippet = good[role], by_role[role], sidecars[role], snippets[role]
            if (any(pins[role] is item for item in checkouts)
                    or pins[role].get("role", role) != role):
                return denied
            if (type(side) is not dict or type(snippet) is not bytes or not (0 < len(snippet) <= 4096)
                    or any(checkout[k] != job[v] for k,v in (
                           ("run_id","run_id"),("job_id","job_id"),("attempt","run_attempt")))
                    or checkout["evidence_id"] != pins[role].get("evidence_id")
                    or side.get("run_id") != str(job["run_id"])
                    or side.get("source_sha") != checkout["checkout_sha"]):
                return denied
            pin = digest_pins[role]
            if not hex_exact(pin, 64) or pin != side.get("step_excerpt_sha256") or pin != sha256(snippet).hexdigest():
                return denied
            norm, approved_writer = adapt(snippet, role, side)
            pairs[role] = norm
            if role == "verifier":
                verifier_writer = approved_writer
        if verifier_writer != pairs["writer"]["run_id"]:
            return denied
        PROOF.validate(pairs["writer"], pairs["verifier"], target)
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError):
        return denied
    used.update(draft)
    return {"accepted": True, "runtime_verified": False}


def bind_registered_pair(gh, pins, checkouts, snippets, sidecars, digest_pins,
                         target, used, *, trusted_ids):
    """Caller supplies an independent, preverified (role, run, attempt, job) registry.
    Never construct this registry from observations. No runtime attestation here.
    """
    denied = {"accepted": False, "runtime_verified": False}
    if type(trusted_ids) is not dict or type(pins) is not dict or set(pins) != set(ROLES):
        return denied
    for entry in trusted_ids:
        if (type(entry) is not tuple or len(entry) != 4 or entry[0] not in ROLES
                or not all(type(n) is int and n > 0 for n in entry[1:])):
            return denied
    bound = {}
    try:
        jobs = verify_actions(gh)
        for role in ROLES:
            job = jobs[role]
            key = (role, job["run_id"], job["run_attempt"], job["job_id"])
            evidence = trusted_ids[key]
            pin = pins[role]
            if (not hex_exact(evidence, 64) or type(pin) is not dict
                    or type(checkouts) not in (list, tuple)
                    or any(pin is item for item in checkouts)
                    or pin.get("evidence_id", evidence) != evidence):
                return denied
            bound[role] = dict(pin, evidence_id=evidence)
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError):
        return denied
    return bind_pair(gh, bound, checkouts, snippets, sidecars, digest_pins, target, used)
