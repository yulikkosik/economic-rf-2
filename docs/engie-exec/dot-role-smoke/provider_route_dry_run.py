"""Engie proof of decision routing only; no client, transport or provider invocation."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

spec = importlib.util.spec_from_file_location("fixed_engie_role", Path(__file__).with_name("role_worker.py"))
engie = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engie)

TASK_ID = "ENGIE-ROUTING-DRY-01"
TASK_KIND = "inspect_dispatch_fixture_read_only"
PROVIDERS = {"copilot", "gemini"}


def task(provider):
    return {"task_id": TASK_ID, "role": "engie", "operation": TASK_KIND, "provider": provider}


def evidence_for(provider):
    return {"source": "synthetic_test_only", "provider": provider,
            "request_sha256": engie.sha(engie.canonical(task(provider))),
            "eligibility": "explicit_included", "cost_microunits": 0, "overage": False}


def dry_route(db, request, evidence):
    selected = request.get("provider")
    if (not isinstance(selected, str) or selected not in PROVIDERS
            or engie.canonical(request) != engie.canonical(task(selected))):
        return {"decision": "deny_unallowlisted_task", "provider_invocations": 0}
    # Included quota evidence here is solely a fixture. It cannot turn on a client.
    if not isinstance(evidence, dict) or engie.canonical(evidence) != engie.canonical(evidence_for(selected)):
        return {"decision": "deny_unverified_or_unbound_free_eligibility", "provider_invocations": 0}
    digest = evidence["request_sha256"]
    with db:
        result = db.execute("insert or ignore into reservation values(?,?)", (selected, digest))
    return {"decision": "would_reserve" if result.rowcount == 1 else "already_reserved",
            "provider": selected, "request_sha256": digest, "provider_invocations": 0}


def main(policy_file):
    policy = engie.policy(Path(policy_file))
    with sqlite3.connect(":memory:") as db:
        db.execute("create table reservation(provider text not null,digest text not null,primary key(provider,digest))")
        # Negative real-status fixtures: no current proven eligibility, never a live probe.
        for provider, status in (("copilot", "latest_launch_unconfirmed"),
                                 ("gemini", "current_included_quota_unverified")):
            response = dry_route(db, task(provider), None)
            assert response == {"decision": "deny_unverified_or_unbound_free_eligibility",
                                "provider_invocations": 0}
            print(json.dumps({"role": "engie", "provider": provider, "evidence_status_fixture": status,
                              "provider_invocations": 0, "model_launch": "blocked"}, sort_keys=True))
        for rejected in ({"cost_microunits": 1}, {"overage": True},
                         {"provider": "gemini"}, {"request_sha256": "0"*64},
                         {"eligibility": "unknown"}):
            result = dry_route(db, task("copilot"), dict(evidence_for("copilot"), **rejected))
            assert result == {"decision": "deny_unverified_or_unbound_free_eligibility", "provider_invocations": 0}
        assert dry_route(db, task("unknown"), None)["decision"] == "deny_unallowlisted_task"
        assert dry_route(db, dict(task("copilot"), operation="run_command"), evidence_for("copilot"))[
            "decision"] == "deny_unallowlisted_task"
        assert db.execute("select count(*) from reservation").fetchone() == (0,)
        print("PASS PROVIDER-ROUTE-DRY-01 unverified Copilot/Gemini, paid/overage, unknown provider and wrong binding denied; zero invocations")
        first = dry_route(db, task("copilot"), evidence_for("copilot"))
        duplicate = dry_route(db, task("copilot"), evidence_for("copilot"))
        assert first["decision"] == "would_reserve" and duplicate["decision"] == "already_reserved"
        assert first["request_sha256"] == duplicate["request_sha256"]
        assert first["provider_invocations"] == duplicate["provider_invocations"] == 0
        assert db.execute("select count(*) from reservation").fetchone() == (1,)
        print(json.dumps(dict(first, role="engie", engine="rule-only", live_launch=False,
                              policy_sha256=engie.sha(policy), reservation_count=1), sort_keys=True))
        print("PASS PROVIDER-ROUTE-DRY-01 exact synthetic free evidence would reserve one pinned task; duplicate did not create another; no model launch")


if __name__ == "__main__":
    main(sys.argv[1])
