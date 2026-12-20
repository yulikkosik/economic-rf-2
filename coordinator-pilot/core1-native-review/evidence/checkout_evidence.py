"""Offline checkout evidence check; metadata is not runtime attestation."""
from hashlib import sha256
import re

ROLES = {"writer", "verifier"}
PATH = "coordinator-pilot/neon-proof-01/probe.py"

def positive(x):
    return type(x) is int and x > 0

def hex_exact(x, length):
    return type(x) is str and re.fullmatch("[0-9a-f]{"+str(length)+"}", x) is not None

def verify_pair(expected, observations, used):
    """expected comes from separately verified run/job metadata and trusted file pins.
    used is a caller-owned local set; no persistence or cross-process replay claim.
    """
    denied = {"accepted": False, "runtime_verified": False}
    if type(expected) is not dict or set(expected) != ROLES or type(observations) not in (list, tuple) or len(observations) != 2:
        return denied
    if type(used) is not set:
        return denied
    roles, keys, evidence_ids = set(), set(), set()
    run_ids, job_ids = set(), set()
    for e in observations:
        if type(e) is not dict or type(e.get("role")) is not str:
            return denied
        role = e["role"]
        if role not in ROLES or role in roles:
            return denied
        pin = expected[role]
        if type(pin) is not dict:
            return denied
        fields = ("run_id", "attempt", "job_id")
        key = tuple(e.get(f) for f in fields)
        want = tuple(pin.get(f) for f in fields)
        if (not all(positive(x) for x in (*key, *want)) or key != want
                or key[1] != 1 or want[1] != 1
                or key[0] in run_ids or key[2] in job_ids or ("job", *key) in used):
            return denied
        evidence = e.get("evidence_id")
        if not hex_exact(evidence, 64) or evidence in evidence_ids or ("evidence", evidence) in used:
            return denied
        checkout = e.get("checkout_sha")
        digest = pin.get("file_sha256")
        raw = e.get("file_bytes")
        if (not hex_exact(checkout, 40) or checkout != pin.get("checkout_sha")
                or e.get("path") != PATH or pin.get("path") != PATH
                or not hex_exact(digest, 64) or type(raw) is not bytes
                or not raw or len(raw) > 1048576 or sha256(raw).hexdigest() != digest):
            return denied
        roles.add(role)
        run_ids.add(key[0])
        job_ids.add(key[2])
        keys.add(key)
        evidence_ids.add(evidence)
    used.update(("job", *k) for k in keys)
    used.update(("evidence", i) for i in evidence_ids)
    return {"accepted": True, "runtime_verified": False}
