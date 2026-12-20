"""Offline hypothetical comment classifier. Never fetches, retries or authenticates."""
import json
import re
import sys

REPO, PR = "yulikkosik/economic-rf-2", 63


def exact(obj, fields):
    return type(obj) is dict and set(obj) == set(fields.split())


def numeric(x):
    return type(x) is int and 0 < x <= 2**63 - 1


def token(x, shape, limit):
    return type(x) is str and len(x) <= limit and re.fullmatch(shape, x) is not None


def unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("duplicate key")
        obj[k] = v
    return obj


def classify(obj):
    if not exact(obj, "expected evidence"):
        return "missing_evidence_hold", None
    expected, evidence = obj["expected"], obj["evidence"]
    # The operator must supply the trusted expected binding independently of the
    # network result. Nothing in this offline file proves GitHub/installation identity.
    if not exact(expected, "task_id generation revision claim_id bot_id installation_id"):
        return "expected_binding_hold", None
    if not (token(expected["task_id"], r"DOT-[A-Z0-9]{1,16}(?:-[A-Z0-9]{1,16}){0,4}", 64)
            and numeric(expected["generation"]) and expected["generation"] <= 999999
            and token(expected["revision"], r"[a-f0-9]{40}", 40) and expected["revision"] != "0" * 40
            and token(expected["claim_id"], r"[a-f0-9]{32}", 32)
            and numeric(expected["bot_id"]) and numeric(expected["installation_id"])):
        return "expected_binding_hold", None
    if not exact(evidence, "mode http_status complete comments correlations"):
        return "missing_evidence_hold", None
    mode, status = evidence["mode"], evidence["http_status"]
    if mode not in ("post_response", "get_reconciliation") or type(status) is not int:
        return "transport_unknown_hold", None
    if status != (201 if mode == "post_response" else 200) or evidence["complete"] is not True:
        return "transport_unknown_hold", None
    comments, correlations = evidence["comments"], evidence["correlations"]
    if (type(comments) is not list or len(comments) > 16 or type(correlations) is not list
            or len(correlations) > 16 or (mode == "post_response" and len(comments) != 1)):
        return "lookup_ambiguous_hold", None

    marker = "DOT-WAKE " + expected["task_id"]
    exact_comments = []
    seen = set()
    for comment in comments:
        if not exact(comment, "repository pr comment_id body author_id"):
            return "malformed_observation_hold", None
        oid = comment["comment_id"]
        if (comment["repository"] != REPO or type(comment["pr"]) is not int or comment["pr"] != PR
                or not numeric(oid) or not numeric(comment["author_id"]) or not isinstance(comment["body"], str)):
            return "malformed_observation_hold", None
        if oid in seen:
            return "lookup_ambiguous_hold", None
        seen.add(oid)
        if comment["body"] == marker:
            exact_comments.append(comment)
    if len(exact_comments) != 1:
        return ("lookup_ambiguous_hold" if exact_comments else "no_exact_match_hold"), None
    match = exact_comments[0]
    if match["author_id"] != expected["bot_id"]:
        return "identity_mismatch_hold", None
    oid = match["comment_id"]
    if len(correlations) != 1:
        return "correlation_missing_or_ambiguous_hold", None
    sidecar = correlations[0]
    if not exact(sidecar, "comment_id task_id generation revision claim_id bot_id installation_id independently_verified"):
        return "correlation_mismatch_hold", None
    if (sidecar["independently_verified"] is not True or type(sidecar["comment_id"]) is not int
            or sidecar["comment_id"] != oid
            or any(type(sidecar[k]) is not type(val) or sidecar[k] != val for k, val in expected.items())):
        return "correlation_mismatch_hold", None
    return "fixture_exact_" + mode, oid


def main():
    try:
        raw = sys.stdin.buffer.read(8193)
        if not 0 < len(raw) <= 8192:
            raise ValueError("invalid length")
        result, oid = classify(json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
    except (ValueError, OSError, RecursionError):
        result, oid = "malformed_observation_hold", None
    output = {"result": result, "runtime_verified": False, "sent": False, "retry_authorized": False}
    if oid is not None:
        output["fixture_comment_id"] = oid
    print(json.dumps(output, sort_keys=True))
    return 0 if oid is not None else 2


if __name__ == "__main__":
    raise SystemExit(main())
