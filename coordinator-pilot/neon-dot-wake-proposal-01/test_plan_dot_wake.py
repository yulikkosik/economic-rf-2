"""Synthetic CLI tests; no transport, clocks, services or live approvals."""
import copy
import json
from pathlib import Path
import subprocess
import sys

CLI = Path(__file__).with_name("plan_dot_wake.py")
identity = {"id": "DOT-FIXTURE-01", "revision": "a" * 40, "recipient": "dot",
            "scope": "notify_approved_dot_task"}
occurrence = "fixture-occurrence-01"
ready = {
    "task": dict(identity, status="ready"),
    "scheduler": {"occurrence_id": occurrence, "authenticated": True},
    "approval": dict(identity, independently_approved=True),
    "claim": dict(identity, occurrence_id=occurrence, claim_id="fixture-claim-01",
                  durable=True, state="newly_acquired"),
    "rate": {"recipient": "dot", "occurrence_id": occurrence, "policy": "normal", "decision": "allowed"},
}
cases = [("exact marker", ready, True), ("empty queue", None, False), ("missing queue", {}, False),
         ("unexpected arbitrary destination", dict(ready, url="https://example.invalid"), False),
         ("missing approval", {k: v for k, v in ready.items() if k != "approval"}, False)]
for label, part, key, value in [
    ("wrong recipient", "task", "recipient", "engie"),
    ("pending task", "task", "status", "pending"),
    ("wrong scope", "task", "scope", "run_code"),
    ("arbitrary marker text", "task", "id", "DOT-TEST\nOther comment"),
    ("invalid revision", "task", "revision", "main"),
    ("unverified scheduler", "scheduler", "authenticated", False),
    ("scheduler boolean impostor", "scheduler", "authenticated", 1),
    ("unreviewed", "approval", "independently_approved", False),
    ("approval revision mismatch", "approval", "revision", "b" * 40),
    ("claim revision mismatch", "claim", "revision", "b" * 40),
    ("claim wrong occurrence", "claim", "occurrence_id", "wrong-occurrence"),
    ("claim not durable", "claim", "durable", False),
    ("already claimed", "claim", "state", "already_claimed"),
    ("unknown outcome", "claim", "state", "outcome_unknown"),
    ("rate capped", "rate", "decision", "capped"),
    ("unknown rate", "rate", "decision", "unknown"),
    ("unapproved rate policy", "rate", "policy", "override"),
    ("incomplete scope", "approval", "scope", None),
]:
    obj = copy.deepcopy(ready)
    obj[part][key] = value
    cases.append((label, obj, False))
obj = copy.deepcopy(ready)
del obj["approval"]["scope"]
cases.append(("scope absent", obj, False))
cases.append(("duplicate input key", '{"task":null,' + json.dumps(ready)[1:], False))
for name, obj, accepted in cases:
    raw = obj if isinstance(obj, str) else json.dumps(obj)
    child = subprocess.run([sys.executable, "-I", "-B", str(CLI)], input=raw, text=True,
                           capture_output=True, timeout=5)
    assert child.returncode == (0 if accepted else 2) and not child.stderr, name
    output = {"classification": "synthetic_proposal_only" if accepted else "refused",
              "sent": False, "runtime_verified": False}
    if accepted:
        output["proposal"] = {"repository": "yulikkosik/economic-rf-2", "pull_number": 63,
                              "body": "DOT-WAKE DOT-FIXTURE-01"}
    assert json.loads(child.stdout) == output, name
    print("PASS", name)
print(f"PASS {len(cases)} offline CLI checks; sends=0")
