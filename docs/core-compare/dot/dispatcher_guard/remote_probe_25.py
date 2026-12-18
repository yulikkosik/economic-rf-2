"""One-shot two-runner GitHub CAS integration, scoped to a dedicated synthetic ref."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.error import HTTPError

from archive_probe import ArchivedAdapter, CODE, PERIOD, dispatch, file_hash
from shared_probe import checked_blob, ARCHIVE_BLOB, TABLE_BLOB, CORE_SHA
from anchored_ancestry import anchored_attempt
from confirm_sandbox_write import confirm_write

REPOSITORY = "yulikkosik/economic-rf-2"
REF = "engie/dispatcher-cas-sandbox-25"
BASE = "256914d34c5498384eb8f85fff3d1166386c7880"
STORE_SHA = "3ca7a7ac69ad87fb7e34bf412bc2902d004541112b708ff42e0c1cce65b7840a"
PATHS = {"docs/chat-history/reservations-v7.json", "coordinator-pilot/sandbox-metadata.json"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def bind(runtime):
    runtime = runtime.resolve()
    original = (runtime / "github_store.py").read_bytes()
    if hashlib.sha256(original).hexdigest() != STORE_SHA or file_hash(runtime / "core.py") != CORE_SHA:
        raise ValueError("pinned AUTH-10 runtime bytes differ")
    old = b'SANDBOX_REF = "engie/coordinator-cas-sandbox"'
    if original.count(old) != 1:
        raise ValueError("unexpected adapter ref declaration")
    sys.path.insert(0, str(runtime))
    spec = importlib.util.spec_from_file_location("dispatcher_sandbox_store", runtime / "github_store.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    scoped = original.replace(old, ('SANDBOX_REF = "' + REF + '"').encode())
    exec(compile(scoped, str(runtime / "github_store.py"), "exec"), mod.__dict__)
    return mod


def open_store(runtime, dry):
    mod = bind(runtime)
    base_path = "/repos/" + REPOSITORY
    read_ref = "/git/ref/heads/" + REF
    write_ref = "/git/refs/heads/" + REF
    opener = build_opener(NoRedirect())
    verification_deadline = None
    def transport(method, url, headers, body):
        u = urlsplit(url)
        path = unquote(u.path)
        if u.scheme != "https" or u.netloc != "api.github.com" or not path.startswith(base_path + "/git/") or u.fragment:
            raise ValueError("URL outside exact Git Data sandbox")
        suffix = path[len(base_path):]
        if method == "GET":
            if not (suffix == read_ref or re.fullmatch(r"/git/(commits|trees|blobs)/[0-9a-f]{40}", suffix)):
                raise ValueError("GET outside allowed sandbox ref and immutable objects")
            if u.query not in {"", "recursive=1"}:
                raise ValueError("unrecognized query")
        else:
            obj = json.loads(body or b"{}")
            if u.query:
                raise ValueError("unexpected write query")
            if method == "POST" and suffix == "/git/trees":
                entries = obj.get("tree", [])
                if len(entries) != 2 or {e["path"] for e in entries} != PATHS:
                    raise ValueError("tree write outside exact sandbox fixture paths")
            elif method == "POST" and suffix == "/git/commits":
                if len(obj.get("parents", [])) != 1:
                    raise ValueError("commit must have one parent")
            elif method == "PATCH" and suffix == write_ref:
                if obj.get("force") is not False:
                    raise ValueError("force is prohibited")
            else:
                raise ValueError("write outside exact sandbox ref")
        if dry:
            raise AssertionError("unexpected transport in offline guard test")
        timeout = 20
        if verification_deadline is not None:
            if method != "GET":
                raise ValueError("verification may only read")
            timeout = min(timeout, verification_deadline - time.monotonic())
            if timeout <= 0:
                raise TimeoutError("sandbox verification read budget expired")
        headers = dict(headers)
        if method == "GET":
            headers.update({"Cache-Control": "no-cache", "Pragma": "no-cache"})
        req = Request(url, data=body, method=method,
                      headers={**headers, "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"]})
        try:
            with opener.open(req, timeout=timeout) as response:
                return mod.HttpResponse(response.status, response.read())
        except HTTPError as e:
            if method == "PATCH" and e.code in (409, 422):
                print(f"sandbox nonforced CAS conflict HTTP {e.code}; verifying exact ancestry", file=sys.stderr)
            return mod.HttpResponse(e.code, e.read())
    class AnchoredSandboxStore(mod.GitHubCASStore):
        def _verify_update_head(self, expected_head):
            nonlocal verification_deadline
            def read(deadline):
                nonlocal verification_deadline
                verification_deadline = deadline
                return self._ref_head()
            def prove(expected, observed, deadline):
                nonlocal verification_deadline
                verification_deadline = deadline
                return self._is_ancestor(expected, observed)
            def report(expected, observed, event):
                print(json.dumps({"verified_candidate": expected, "observed_head": observed,
                                  "read_status": event}), file=sys.stderr)
            try:
                if confirm_write(expected_head, read, prove, report,
                                 transient=(mod.GitHubStoreError, OSError)):
                    return True
            finally:
                verification_deadline = None
            raise mod.UnknownRefUpdateOutcome("write confirmation budget expired; do not repeat the write")

        def _is_ancestor(self, ancestor, descendant):
            try:
                return anchored_attempt(ancestor, descendant, BASE, self._commit_parents)
            except ValueError as err:
                raise mod.GitHubAPIError("sandbox ancestry not proven; refusing to retry") from err

    return mod, AnchoredSandboxStore("yulikkosik", "economic-rf-2", transport, ref=REF)


def main(a):
    mod, store = open_store(a.runtime, a.mode == "offline")
    from core import Coordinator, DispatchNeedsReconciliation, ReservationConflict, validate_v7

    if a.mode == "offline":
        try:
            store.compare_and_swap(BASE, {}, precondition=lambda _: None)
        except mod.UnsupportedLeaseBoundWrite:
            print("PASS exact sandbox adapter load and lease-bound writes still blocked before transport")
            return
        raise AssertionError("lease precondition accepted")
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY or os.environ.get("GITHUB_REF") != "refs/heads/dot/dispatcher-guard-22" or os.environ.get("GITHUB_RUN_ATTEMPT") != "1":
        raise RuntimeError("not the authorized one-shot candidate event")
    checked_blob(a.archive, ARCHIVE_BLOB)
    checked_blob(a.table, TABLE_BLOB)
    table_before = file_hash(a.table)
    origin = hashlib.sha256(("archive-v1:shared-25:" + CODE + ":" + PERIOD + ":" + file_hash(a.archive) + ":" + table_before).encode()).hexdigest()
    plan = "DOT-REMOTE-" + origin
    scope = f"table1/{CODE}/{PERIOD}"
    snap = store.load()
    if a.mode == "seed":
        if snap.revision != BASE or "dot" in snap.value["reservations_v7"]["plans"]:
            raise RuntimeError("sandbox not at reviewed start; no retries or reset")
        value = snap.value
        legacy_plans = dict(value["reservations_v7"]["plans"])
        history = list(value["reservations_v7"]["history"])
        if legacy_plans != {"android": None, "astra": None, "gemini": None}:
            raise AssertionError("unexpected isolated seed fixture")
        value["reservations_v7"]["plans"]["dot"] = None
        value["reservations_v7"]["participant_policy"]["active"].append("dot")
        validate_v7(value["reservations_v7"])
        if not store.compare_and_swap(BASE, value):
            raise RuntimeError("stale seed; stop")
        fresh = store.load()
        fresh_plans = fresh.value["reservations_v7"]["plans"]
        if fresh_plans != {**legacy_plans, "dot": None} or fresh.value["reservations_v7"]["history"] != history:
            raise AssertionError("sandbox fresh read differs")
        print("PASS one non-forced fixture seed; preserved all pre-existing slots and history", fresh.revision)
        return
    if a.mode == "verify":
        row = snap.value["dispatch_intents"][snap.value["intent_by_reservation"][plan]]
        if row["state"] != "dispatched" or not re.fullmatch(r"sha256:[0-9a-f]{64}", row["run_ref"]):
            raise AssertionError("no positive persisted receipt")
        if store.compare_and_swap(BASE, snap.value) or store.load().revision != snap.revision:
            raise AssertionError("stale CAS changed the sandbox")
        try:
            store.compare_and_swap(snap.revision, snap.value, precondition=lambda _: None)
        except mod.UnsupportedLeaseBoundWrite:
            print(json.dumps({"status": "verified", "head": snap.revision, "receipt": row["run_ref"],
                              "stale": "blocked", "lease_bound": "blocked"}))
            return
        raise AssertionError("remote lease writes unexpectedly allowed")
    assert a.mode == "worker"
    adapter = ArchivedAdapter(a.archive)
    if a.work.exists():
        raise RuntimeError("requires clean job directory")
    core = Coordinator(store)
    try:
        core.reserve("dot", plan, scope, ["Evaluate one archived fuel candidate"],
                     source=origin, started_at="2026-12-18T10:16:00Z")
    except ReservationConflict:
        existing = store.load().value
        slot = existing["reservations_v7"]["plans"]["dot"]
        if not slot or slot["id"] != plan or slot["scope"] != scope or existing["reservation_origins"].get(plan) != origin:
            raise
    def evaluate(intent):
        receipt = a.work / "dispatch.json"
        report = dispatch(adapter, table_path=a.table, lineage_path=None, output_dir=a.work / "out",
                          evidence_dir=a.work / "evidence", artifact_path=receipt,
                          max_candidates=1, max_retries=0)
        if report["status"] != "blocked" or adapter.fetches != 1 or (a.work / "out").exists():
            raise AssertionError("archive unexpectedly admitted")
        return "sha256:" + file_hash(receipt)
    try:
        ident, ref = core.dispatch_once(plan, evaluate)
        row = store.load().value["dispatch_intents"][ident]
        if row["state"] != "dispatched" or row["run_ref"] != ref:
            raise AssertionError("remote receipt differs from actual local result")
        outcome = "evaluated"
    except DispatchNeedsReconciliation:
        current = store.load()
        ident = current.value["intent_by_reservation"][plan]
        row = current.value["dispatch_intents"][ident]
        if adapter.fetches != 0 or a.work.exists():
            raise AssertionError("duplicate runner performed effects")
        outcome = "held_no_new_effect"
    if file_hash(a.table) != table_before:
        raise AssertionError("input table changed")
    print(json.dumps({"outcome": outcome, "intent": ident, "fetches": adapter.fetches, "state": row["state"]}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("offline", "seed", "worker", "verify"))
    for name in ("runtime", "archive", "table", "work"):
        p.add_argument(name, type=Path)
    main(p.parse_args())
