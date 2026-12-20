"""Offline front door for independently sourced #62 evidence. Never attests live runs."""
import argparse
import base64
import binascii
import json
from pathlib import Path
import sys
from bind_proof_pair import bind_pair
from checkout_evidence import hex_exact
from validate_actions_metadata import unique

ROLES = ("writer", "verifier")
HASHES = ("nonce_sha256", "payload_sha256", "receipt_sha256")
COMMON = {"kind", "role", "run_id", "job_id", "attempt", "excerpt_sha256",
          "session_user", "current_user", *HASHES}
TAIL = {"writer": {"committed"}, "verifier": {"sqlstate", "read_write", "rollback_observed",
         "rows_before", "rows_after", "probe_rows_before", "probe_rows_after"}}


def strict(obj, keys):
    return type(obj) is dict and set(obj) == set(keys)


def read(path):
    with Path(path).open("rb") as source:
        raw = source.read(65537)
    if not 0 < len(raw) <= 65536:
        raise ValueError("size")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def validate(policy, observed):
    if not strict(policy, ("github", "checkout_pins", "excerpt_pins", "target", "current")):
        return "missing_pinned_policy"
    if not strict(observed, ("github", "checkout", "snippets", "sidecars", "native_witnesses")):
        return "missing_observed_evidence"
    current, witnesses = policy["current"], observed["native_witnesses"]
    if (not strict(current, HASHES) or not all(hex_exact(current[k], 64) and current[k] != "0"*64 for k in HASHES)
            or not all(strict(observed[k], ROLES) for k in ("snippets", "native_witnesses"))
            or not strict(policy["github"], ROLES) or not strict(policy["excerpt_pins"], ROLES)):
        return "missing_independent_current_witness"
    for role in ROLES:
        w, expected = witnesses[role], policy["github"][role]
        if not strict(w, COMMON | TAIL[role]):
            return role + "_native_witness_missing"
        login = "neon_proof_" + role
        if (w["kind"] != "native_db_probe"
                or w["role"] != role or w["session_user"] != login or w["current_user"] != login
                or type(w["run_id"]) is not int or type(w["job_id"]) is not int
                or w["run_id"] != expected["run_id"] or w["job_id"] != expected["job_id"]
                or type(w["attempt"]) is not int or w["attempt"] != 1
                or w["excerpt_sha256"] != policy["excerpt_pins"][role]):
            return role + "_native_witness_binding"
        if any(w[k] != current[k] for k in HASHES):
            return role + "_current_digest_mismatch"
        if role == "writer":
            if w["committed"] is not True:
                return "writer_commit_unproven"
        else:
            counts = {"rows_before": 1, "rows_after": 1, "probe_rows_before": 0, "probe_rows_after": 0}
            if (w["sqlstate"] != "42501" or w["read_write"] is not True or w["rollback_observed"] is not True
                    or any(type(w[k]) is not int or w[k] != v for k, v in counts.items())):
                return "verifier_denial_or_rollback_unproven"
        # The prior bridge checks exact sanitized excerpt digest and reparses both stdout lines.
        excerpt = observed["snippets"][role]
        if type(excerpt) is not str:
            return role + "_invalid_excerpt"
        # Exact emitter has only one JSON line. Accept its native UTC line prefix, not other text.
        first = excerpt.splitlines()[0]
        first = first[first.index("{"):]
        probe = json.loads(first, object_pairs_hook=unique)
        if any(probe.get(k) != current[k] for k in ("nonce_sha256", "receipt_sha256")):
            return role + "_excerpt_current_digest_mismatch"
    checkouts = []
    for item in observed["checkout"]:
        decoded = dict(item)
        decoded["file_bytes"] = base64.b64decode(decoded.pop("file_bytes_b64"), validate=True)
        checkouts.append(decoded)
    ok = bind_pair({"expected": policy["github"], "github": observed["github"]},
                   policy["checkout_pins"], checkouts,
                   {k: v.encode("utf-8") for k, v in observed["snippets"].items()},
                   observed["sidecars"], policy["excerpt_pins"], policy["target"], set())
    return None if ok["accepted"] else "upstream_pair_binding_denied"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--observed", required=True)
    args = parser.parse_args()
    try:
        reason = validate(read(args.policy), read(args.observed))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError,
            RecursionError, binascii.Error):
        reason = "malformed_evidence"
    report = {"runtime_verified": False}
    if reason is None:
        report.update(result="offline_acceptance_consistent")
    else:
        report.update(result="hold", reason=reason)
    print(json.dumps(report, sort_keys=True))
    return 0 if reason is None else 2


if __name__ == "__main__":
    raise SystemExit(main())
