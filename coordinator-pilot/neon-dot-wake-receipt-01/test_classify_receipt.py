"""Run exact offline CLI using no transport or services."""
import copy
import json
from pathlib import Path
import subprocess
import sys

CLI = Path(__file__).with_name("classify_receipt.py")
expected = {"task_id": "DOT-FIXTURE-01", "generation": 1, "revision": "a" * 40,
            "claim_id": "1" * 32, "bot_id": 123, "installation_id": 456}
comment = {"repository": "yulikkosik/economic-rf-2", "pr": 63, "comment_id": 42,
           "body": "DOT-WAKE DOT-FIXTURE-01", "author_id": 123}
evidence = {"mode": "get_reconciliation", "http_status": 200, "complete": True,
            "comments": [comment], "correlations": [dict(expected, comment_id=42, independently_verified=True)]}
good = {"expected": expected, "evidence": evidence}
cases = [("exact GET evidence", good, "fixture_exact_get_reconciliation")]
cases.append(("exact direct response", dict(good, evidence=dict(evidence, mode="post_response", http_status=201)),
              "fixture_exact_post_response"))
for label, update, result in [
    ("uncertain POST timeout", {"mode": "post_response", "http_status": 0}, "transport_unknown_hold"),
    ("post response wrong HTTP status", {"mode": "post_response", "http_status": 202}, "transport_unknown_hold"),
    ("rate response unclear", {"http_status": 429}, "transport_unknown_hold"),
    ("incomplete lookup", {"complete": False}, "transport_unknown_hold"),
    ("zero matches", {"comments": []}, "no_exact_match_hold"),
    ("multiple matches", {"comments": [comment, dict(comment, comment_id=43)]}, "lookup_ambiguous_hold"),
    ("same comment id observed twice", {"comments": [comment, comment]}, "lookup_ambiguous_hold"),
    ("wrong destination PR", {"comments": [dict(comment, pr=64)]}, "malformed_observation_hold"),
    ("wrong destination repo", {"comments": [dict(comment, repository="other/repo")]}, "malformed_observation_hold"),
    ("boolean comment ID", {"comments": [dict(comment, comment_id=True)]}, "malformed_observation_hold"),
    ("arbitrary destination URL", {"comments": [dict(comment, url="https://example.invalid")]},
     "malformed_observation_hold"),
    ("changed marker", {"comments": [dict(comment, body=comment["body"] + " ")]}, "no_exact_match_hold"),
    ("wrong bot ID", {"comments": [dict(comment, author_id=999)]}, "identity_mismatch_hold"),
    ("no sidecar proof", {"correlations": []}, "correlation_missing_or_ambiguous_hold"),
    ("multiple sidecar proofs", {"correlations": evidence["correlations"] * 2}, "correlation_missing_or_ambiguous_hold"),
]:
    cases.append((label, dict(good, evidence=dict(evidence, **update)), result))
for field, bad in [("generation", 2), ("revision", "b" * 40), ("claim_id", "2" * 32),
                   ("installation_id", 457), ("task_id", "DOT-DIFFERENT"), ("comment_id", 43),
                   ("independently_verified", False)]:
    g = copy.deepcopy(good)
    g["evidence"]["correlations"][0][field] = bad
    cases.append((field + " mismatch", g, "correlation_mismatch_hold"))
cases.append(("duplicate JSON key", '{"expected":null,' + json.dumps(good)[1:], "malformed_observation_hold"))

for name, obj, expected_result in cases:
    raw = obj if type(obj) is str else json.dumps(obj)
    completed = subprocess.run([sys.executable, "-I", "-B", str(CLI)], input=raw, text=True,
                               capture_output=True, timeout=5)
    accepted = expected_result.startswith("fixture_exact")
    wanted = {"result": expected_result, "sent": False, "runtime_verified": False, "retry_authorized": False}
    if accepted:
        wanted["fixture_comment_id"] = 42
    assert completed.returncode == (0 if accepted else 2) and not completed.stderr, name
    assert json.loads(completed.stdout) == wanted, (name, completed.stdout)
    print("PASS", name)
print(f"PASS {len(cases)} exact synthetic CLI paths; no network/sends/authorized retries")
