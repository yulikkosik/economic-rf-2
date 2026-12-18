"""GitHub readiness observation only. Exit 0 means report built, never a go-ahead."""
import argparse
import base64
import hashlib
import json
import os
import re
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = "yulikkosik/economic-rf-2"
API = "https://api.github.com/repos/" + REPO
MAIN = "main"
SYNC = "engie-chat-sync"
BACKUP = "engie/core-cutover-backup-20261218"
PIN_BACKUP = "55cc46be5bd8041be9726e6fd4d3765194f27927"
CALLER = ".github/workflows/economic-dispatcher-scheduled.yml"
CALLEE = ".github/workflows/economic-dispatcher.yml"
V7 = "docs/chat-history/reservations-v7.json"
TABLE = "reports/block0051/table1.csv"
BASELINE = {V7: "093ca0271eb434a58340dc039ada75e3640cafb9",
            TABLE: "82c2148ccdb1528a6587ee73a0831d33444026b5"}
TARGET = f"{REPO}/{CALLEE}@{SYNC}"
READ_LIMIT = 2_000_000
SHA = re.compile(r"[0-9a-f]{40}\Z")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ObservationError(Exception):
    def __init__(self, status):
        self.status = status


class GitHub:
    def __init__(self, token):
        self.headers = {"Accept": "application/vnd.github+json", "Cache-Control": "no-cache"}
        if token:
            self.headers["Authorization"] = "Bearer " + token
        self.opener = build_opener(NoRedirect())

    def _get(self, path):
        try:
            with self.opener.open(Request(API + path, method="GET", headers=self.headers), timeout=12) as r:
                raw = r.read(READ_LIMIT + 1)
            if len(raw) > READ_LIMIT:
                raise ValueError("bounded response")
            return json.loads(raw)
        except HTTPError as exc:
            raise ObservationError(f"http_{exc.code}") from None
        except (OSError, ValueError):
            raise ObservationError("unverified_read") from None

    def head(self, ref):
        if ref not in {MAIN, SYNC, BACKUP}:
            raise ValueError("ref not allowlisted")
        doc = self._get("/git/ref/heads/" + quote(ref, safe="/"))
        obj = doc.get("object", {})
        result = obj.get("sha", "")
        if doc.get("ref") != "refs/heads/" + ref or obj.get("type") != "commit" or not SHA.fullmatch(result):
            raise ObservationError("unverified_ref")
        return result

    def file(self, path, commit):
        if path not in {CALLER, CALLEE, V7, TABLE} or not SHA.fullmatch(commit):
            raise ValueError("path or immutable ref not allowlisted")
        result = self._get("/contents/" + path + "?ref=" + commit)
        try:
            if result["type"] != "file" or result["path"] != path or result["encoding"] != "base64":
                raise ValueError("unexpected object")
            encoded = "".join(result["content"].splitlines()).encode("ascii")
            raw = base64.b64decode(encoded, validate=True)
            blob = hashlib.sha1(("blob %d\0" % len(raw)).encode("ascii") + raw).hexdigest()
            if result["sha"] != blob or result["size"] != len(raw):
                raise ValueError("blob mismatch")
            return blob, raw
        except (AttributeError, KeyError, TypeError, ValueError):
            raise ObservationError("unverified_blob") from None


def review(api):
    reasons = ["authoritative_production_db_unverified", "exclusive_writer_control_unverified"]
    report = {"verdict": "BLOCKED", "authorizes_write": False,
              "reason_codes": reasons, "refs": {}, "caller": {"path": CALLER},
              "callee": {"path": CALLEE, "declared_target": None, "status": "unverified"}}
    files = report["files"] = {}
    heads = report["refs"]
    for ref in (MAIN, SYNC, BACKUP):
        try:
            heads[ref] = api.head(ref)
        except ObservationError:
            reasons.append("ref_unverified:" + ref)
    if heads.get(BACKUP) != PIN_BACKUP:
        reasons.append("backup_ref_moved_or_unverified")
    if MAIN in heads:
        try:
            caller_blob, caller_bytes = api.file(CALLER, heads[MAIN])
            report["caller"]["blob"] = caller_blob
            workflow = caller_bytes.decode("utf-8")
            mappings = re.findall(r"(?m)^    uses: ([^\s#]+)\s*$", workflow)
            if mappings != [TARGET]:
                reasons.append("caller_target_unrecognized")
            else:
                report["callee"]["declared_target"] = TARGET
        except (ObservationError, UnicodeError):
            reasons.append("caller_unverified")
    if report["callee"]["declared_target"] and SYNC in heads:
        try:
            callee_blob, _ = api.file(CALLEE, heads[SYNC])
            report["callee"].update(status="resolved_readable", blob=callee_blob, commit=heads[SYNC])
        except ObservationError as exc:
            report["callee"].update(status=exc.status, commit=heads[SYNC])
            reasons.append("scheduled_target_404" if exc.status == "http_404" else "scheduled_target_unverified")
    for ref in (SYNC, BACKUP):
        for path, expected in BASELINE.items():
            label = ref + ":" + path
            try:
                blob, _ = api.file(path, heads[ref])
                files[label] = {"blob": blob, "baseline_match": blob == expected}
            except (KeyError, ObservationError):
                files[label] = {"baseline_match": False}
            if not files[label]["baseline_match"]:
                reasons.append("fixture_moved_or_unverified:" + label)
    for ref, pinned in heads.items():
        try:
            stable = api.head(ref) == pinned
        except ObservationError:
            stable = False
        if not stable:
            reasons.append("snapshot_moved_or_unverified:" + ref)
    return report


def self_test():
    class Fixture:
        def __init__(self, failure=None):
            self.failure = failure
        def head(self, ref):
            return {MAIN: "1"*40, SYNC: "2"*40, BACKUP: PIN_BACKUP}[ref]
        def file(self, path, commit):
            if path == CALLER:
                assert commit == "1"*40
                return "3"*40, ("jobs:\n  dispatch:\n    uses: "+TARGET+"\n").encode()
            if path == CALLEE:
                assert commit == "2"*40
                if self.failure:
                    raise ObservationError(self.failure)
                return "4"*40, b"on: workflow_call\n"
            return BASELINE[path], b"mock fixture"
    actual = review(Fixture())
    assert actual["callee"]["status"] == "resolved_readable"
    assert actual["callee"]["blob"] == "4"*40 and actual["verdict"] == "BLOCKED"
    assert actual["authorizes_write"] is False and len(actual["reason_codes"]) == 2
    missing = review(Fixture("http_404"))
    assert missing["callee"]["status"] == "http_404" and "scheduled_target_404" in missing["reason_codes"]
    assert "blob" not in missing["callee"] and missing["authorizes_write"] is False
    denied = review(Fixture("http_403"))
    assert denied["callee"]["status"] == "http_403" and "scheduled_target_unverified" in denied["reason_codes"]
    assert all(f["baseline_match"] for f in actual["files"].values())
    print("PASS READINESS-PREFLIGHT-31 mocked readable target with blob, 404 blocked, and 403 unverified; no write authorization")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    else:
        report = review(GitHub(os.environ.get("GITHUB_TOKEN")))
        print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
