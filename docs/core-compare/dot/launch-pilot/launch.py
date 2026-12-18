"""Two GitHub inputs, one disposable V7 queue. No production connections."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path

from core import Coordinator, LocalFileBackend, ReservationConflict, migrate_v7_for_dot_pilot

BRANCH = "refs/heads/dot/memory-integration-07"
REPO = "yulikkosik/economic-rf-2"
PLAN = "DOT-CORE-LAUNCH-04-SMOKE"
SCOPE = "docs/core-compare/dot/launch-pilot"
FIXTURE_SHA = "f49f74d562c73fae3093cc282361707e96d46f1978976dd1119b571ce62b0e50"


def authorize(env, payload):
    event = env.get("GITHUB_EVENT_NAME")
    if (env.get("GITHUB_REPOSITORY") != REPO or env.get("GITHUB_REF") != BRANCH
            or event not in {"push", "workflow_dispatch"}):
        raise PermissionError("Wrong repository, branch or event")
    sender = payload.get("sender", {})
    if (payload.get("repository", {}).get("id") != 1493642304
            or env.get("GITHUB_ACTOR") != "yulikkosik"
            or env.get("GITHUB_TRIGGERING_ACTOR") != "yulikkosik"
            or sender.get("id") != 368142780
            or sender.get("login") != "yulikkosik" or sender.get("type") != "User"):
        raise PermissionError("This sandbox only accepts the repository owner's identity")
    if event == "push" and (payload.get("ref") != BRANCH or payload.get("deleted") is not False):
        raise PermissionError("Not a push to the pilot ref")
    return event


def launch(env, payload, fixture, sandbox):
    source = authorize(env, payload)
    raw = fixture.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA:
        raise ValueError("Not the exact test fixture")
    doc = migrate_v7_for_dot_pilot(json.loads(raw))
    sandbox.mkdir(mode=0o700, parents=True, exist_ok=True)
    state = sandbox / "v7-state.json"
    with (sandbox / "init.lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if not state.exists():
            snapshot = sandbox / "fixture.json"
            snapshot.write_text(json.dumps(doc), encoding="utf-8")
            LocalFileBackend.from_fixture(snapshot, state)
    backend = LocalFileBackend(state)
    c = Coordinator(backend)
    try:
        # 'manual' records owner approval of this fixed smoke task in the V7 core;
        # the separate receipt records the actual GitHub event.
        c.reserve("dot", PLAN, SCOPE, ["Run isolated deterministic queue check"],
                  source="manual", started_at="2026-12-18")
    except ReservationConflict:
        # A retry of this fixed plan never starts another dispatcher. An unrelated
        # reservation conflict is an error, not success.
        if (backend.load().value["reservations_v7"]["plans"].get("dot") or {}).get("id") != PLAN:
            raise
        return {"outcome": "already_reserved_no_new_effect", "event": source}

    def effect(intent):
        with (sandbox / "receipt.json").open("x", encoding="utf-8") as fh:
            json.dump(dict(plan=PLAN, intent=intent, event=source, value=7 * 6), fh)
            fh.flush()
            os.fsync(fh.fileno())
        return "local://dot-launch-04/receipt"

    intent, _ = c.dispatch_once(PLAN, effect)
    current = backend.load().value["reservations_v7"]
    original = json.loads(raw)
    if (any(current["plans"][k] != v for k, v in original["plans"].items())
            or current["history"] != original["history"] or fixture.read_bytes() != raw):
        raise AssertionError("A preexisting V7 slot, history or input changed")
    return {"outcome": "dispatched", "event": source, "intent": intent, "value": 42}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("fixture", type=Path)
    p.add_argument("sandbox", type=Path)
    a = p.parse_args()
    payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    print(json.dumps(launch(os.environ, payload, a.fixture, a.sandbox), sort_keys=True))


if __name__ == "__main__":
    main()
