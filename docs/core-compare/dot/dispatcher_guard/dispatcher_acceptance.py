"""Offline acceptance probe for gemini-pilot/dispatcher.py.

Run from an isolated candidate checkout:
    python3 -B <path>/dispatcher_acceptance.py --pilot ./gemini-pilot

Zero means both safety predicates passed. On the pinned baseline, expect 1.
Only synthetic inputs, temporary directories, and the existing FakeAdapter.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def paths(case):
    return sorted(str(p.relative_to(case)) for p in case.rglob("*") if p.is_file())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def inspect_dispatch(options):
    sys.path.insert(0, str(options.pilot.resolve()))
    from test_dispatcher import FakeAdapter, IngestionError, TestDispatcher

    failures = []
    fixture = TestDispatcher()
    fixture.setUp()
    try:
        original = digest(fixture.table)
        fixture.artifact.parent.mkdir(parents=True)
        fixture.artifact.write_text("unrecognized pre-existing result\n", encoding="utf-8")
        before = paths(fixture.root)
        saved = digest(fixture.artifact)
        adapter = FakeAdapter([fixture.request], fixture.payload)
        try:
            report = fixture.run_dispatch(adapter)
            rejected = isinstance(report, dict) and report.get("status") == "blocked"
        except IngestionError:
            rejected = True
        writes = sorted(set(paths(fixture.root)) - set(before))
        good = rejected and digest(fixture.artifact) == saved and not writes and adapter.fetch_calls == 0
        if not good:
            failures.append("unknown-result-precheck")
        print(json.dumps({"case": "unknown-result-precheck", "pass": good,
                          "fetches": adapter.fetch_calls, "created": writes}))
        if original != digest(fixture.table):
            raise AssertionError("input table changed")
    finally:
        fixture.tearDown()

    fixture = TestDispatcher()
    fixture.setUp()
    try:
        original = digest(fixture.table)
        adapter = FakeAdapter([fixture.request], fixture.payload)
        initial = fixture.run_dispatch(adapter)
        if initial["entries"][0]["status"] != "ingested" or adapter.fetch_calls != 1:
            raise AssertionError("first synthetic job did not accept once")
        first = fixture.artifact.read_bytes()
        if json.loads(first) != initial:
            raise AssertionError("first artifact does not match first result")
        with TemporaryDirectory(prefix="dot-replay-job-") as second:
            job = Path(second)
            replay_artifact = job / "dispatch.json"
            # Model a different job receiving the prior receipt/handoff intact.
            replay_artifact.write_bytes(first)
            before = paths(job)
            second_adapter = FakeAdapter([fixture.request], fixture.payload)
            outcome = "error"
            reply = None
            try:
                reply = fixture.run_dispatch(second_adapter, output_dir=job / "out",
                                             evidence_dir=job / "evidence",
                                             artifact_path=replay_artifact)
                outcome = reply.get("status", "") if isinstance(reply, dict) else ""
            except IngestionError:
                outcome = "rejected"
            writes = sorted(set(paths(job)) - set(before))
            safe_result = reply == initial or outcome in {"rejected", "blocked", "replayed"}
            good = safe_result and replay_artifact.read_bytes() == first and not writes and second_adapter.fetch_calls == 0
            if not good:
                failures.append("cross-job-replay")
            print(json.dumps({"case": "cross-job-replay", "pass": good,
                              "fetches": second_adapter.fetch_calls, "created": writes,
                              "reported": outcome}))
        if original != digest(fixture.table):
            raise AssertionError("input table changed")
    finally:
        fixture.tearDown()
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", required=True, type=Path)
    raise SystemExit(inspect_dispatch(parser.parse_args()))
