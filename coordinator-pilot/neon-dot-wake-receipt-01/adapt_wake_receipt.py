"""Normalize fixture receipt into typed native parameters. Never executes SQL."""
import importlib.util
import json
from pathlib import Path
import sys
from uuid import UUID

spec = importlib.util.spec_from_file_location("receipt", Path(__file__).with_name("classify_receipt.py"))
receipt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receipt)
REPO, PR = receipt.REPO, receipt.PR


def adapt(record):
    if not receipt.exact(record, "planner_output claim receipt_input correlated_execution"):
        return "missing_boundary_evidence_hold", None
    plan, claim, evidence, binding = [record[k] for k in
                                     ("planner_output", "claim", "receipt_input", "correlated_execution")]
    if not receipt.exact(claim, "recipient task_id generation revision approval_digest occurrence_id claim_uuid state"):
        return "claim_schema_hold", None
    if claim["recipient"] != "dot" or claim["state"] != "outcome_unknown":
        return "claim_not_eligible_hold", None
    if not (receipt.token(claim["claim_uuid"], r"[a-f0-9-]{36}", 36)
            and receipt.token(claim["approval_digest"], r"[a-f0-9]{64}", 64)
            and claim["approval_digest"] != "0" * 64
            and receipt.token(claim["occurrence_id"], r"[A-Za-z0-9_-]{1,96}", 96)):
        return "claim_schema_hold", None
    try:
        handle = UUID(claim["claim_uuid"])
    except ValueError:
        return "claim_schema_hold", None
    if str(handle) != claim["claim_uuid"]:
        return "claim_schema_hold", None

    verdict, comment_id = receipt.classify(evidence)
    if verdict != "fixture_exact_get_reconciliation":
        return "receipt_not_uniquely_reconciled_hold", None
    expected = evidence["expected"]
    if (any(type(claim[k]) is not type(expected[k]) or claim[k] != expected[k]
            for k in ("task_id", "generation", "revision")) or expected["claim_id"] != handle.hex):
        return "claim_receipt_binding_hold", None
    wanted = {"comment_id": comment_id, "approval_digest": claim["approval_digest"],
              "occurrence_id": claim["occurrence_id"], "claim_uuid": claim["claim_uuid"],
              "independently_verified": True}
    if (not receipt.exact(binding, "comment_id approval_digest occurrence_id claim_uuid independently_verified")
            or any(type(binding[k]) is not type(v) or binding[k] != v for k, v in wanted.items())):
        return "execution_binding_hold", None
    body = "DOT-WAKE " + claim["task_id"]
    if (not receipt.exact(plan, "classification runtime_verified sent proposal")
            or plan["runtime_verified"] is not False or plan["sent"] is not False
            or plan["classification"] != "synthetic_proposal_only"
            or not receipt.exact(plan["proposal"], "repository pull_number body")
            or type(plan["proposal"]["pull_number"]) is not int
            or plan["proposal"] != {"repository": REPO, "pull_number": PR, "body": body}):
        return "planner_binding_hold", None
    values = [claim[k] for k in ("recipient", "task_id", "generation", "revision", "approval_digest",
                                 "occurrence_id", "claim_uuid")]
    return "fixture_parameters_only", values + [REPO, PR, body, f"MOCK-github-comment-{comment_id}"]


def main():
    values = None
    try:
        raw = sys.stdin.buffer.read(16385)
        if not 0 < len(raw) <= 16384:
            raise ValueError("invalid length")
        result, values = adapt(json.loads(raw.decode("utf-8"), object_pairs_hook=receipt.unique))
    except (OSError, ValueError, RecursionError):
        result = "malformed_observation_hold"
    output = {"result": result, "sent": False, "runtime_verified": False, "retry_authorized": False}
    if values is not None:
        output["fixture_parameters"] = values
    print(json.dumps(output, sort_keys=True))
    return 0 if values is not None else 2


if __name__ == "__main__":
    raise SystemExit(main())
