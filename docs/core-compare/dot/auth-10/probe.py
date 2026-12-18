"""One-shot, bounded GitHub authentication probe for the checked runtime."""
import copy
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request

from github_store import GitHubCASStore, HttpResponse, UnsupportedLeaseBoundWrite

REPO = "yulikkosik/economic-rf-2"
ORIGIN = "https://api.github.com/repos/" + REPO
SANDBOX = "engie/coordinator-cas-sandbox"
BASE = "fbfd842335a4c6fb6a2c1c3e52093e20be44e7a8"
FIXTURE = "docs/chat-history/reservations-v7.json"
FIXTURE_BLOB = "3bbe7b88d2267f920e524c372c27c009155f0e73"
METADATA = "coordinator-pilot/sandbox-metadata.json"
MARKER = "DOT-CORE-AUTH-10"
VALUE = "isolated GitHub Actions token probe"
HEX = r"[0-9a-f]{40}"
MAX_BYTES = 16 * 1024 * 1024


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def digest_blob(value):
    return hashlib.sha1(b"blob " + str(len(value)).encode() + b"\0" + value).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_once(method, url, headers, body):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    req = urllib.request.Request(url, method=method, data=body, headers=headers)
    try:
        reply = opener.open(req, timeout=20)
    except urllib.error.HTTPError as reply:
        return HttpResponse(reply.code, b"")
    with reply:
        data = reply.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise RuntimeError("oversized API response")
        return HttpResponse(reply.status, data)


class Transport:
    def __init__(self, token, sender=request_once):
        if not token or any(c.isspace() for c in token):
            raise ValueError("native credential unavailable")
        self.token = token
        self.sender = sender
        self.base_tree = None
        self.write_tree = None
        self.write_commit = None
        self.patch_attempts = 0
        self.get_after_patch = 0
        self.metadata_bytes = None
        self.tree_attempts = 0
        self.commit_attempts = 0

    def __call__(self, method, url, headers, body):
        if not url.startswith(ORIGIN + "/"):
            raise ValueError("unexpected API origin or repository")
        path = url[len(ORIGIN):]
        if method == "GET":
            permitted = (path == "/git/ref/heads/" + SANDBOX
                         or re.fullmatch("/git/(commits|blobs)/" + HEX, path)
                         or re.fullmatch("/git/trees/" + HEX + r"\?recursive=1", path))
            if not permitted or body is not None:
                raise ValueError("unexpected read")
            self.get_after_patch += int(bool(self.patch_attempts))
        elif (method, path) == ("POST", "/git/trees"):
            self.tree_attempts += 1
            if self.tree_attempts != 1 or not self.metadata_bytes or not self.base_tree:
                raise ValueError("unexpected tree write")
            raw = json.loads(body)
            if set(raw) != {"base_tree", "tree"} or raw["base_tree"] != self.base_tree:
                raise ValueError("unexpected tree base")
            entries = raw["tree"]
            if len(entries) != 2 or any(set(e) != {"path", "mode", "type", "content"}
                                        or e["mode"] != "100644" or e["type"] != "blob"
                                        for e in entries):
                raise ValueError("unexpected tree entries")
            fixture, metadata = entries
            if (fixture["path"] != FIXTURE
                    or digest_blob(fixture["content"].encode()) != FIXTURE_BLOB
                    or metadata["path"] != METADATA
                    or metadata["content"].encode() != self.metadata_bytes):
                raise ValueError("unexpected change outside the synthetic marker")
            # Reuse the existing sandbox fixture blob without submitting a write for it.
            raw["tree"] = [metadata]
            body = canonical(raw)
        elif (method, path) == ("POST", "/git/commits"):
            self.commit_attempts += 1
            raw = json.loads(body)
            if (self.commit_attempts != 1 or not self.write_tree
                    or set(raw) != {"tree", "parents", "message"}
                    or raw["tree"] != self.write_tree or raw["parents"] != [BASE]):
                raise ValueError("unexpected commit")
        elif (method, path) == ("PATCH", "/git/refs/heads/" + SANDBOX):
            raw = json.loads(body)
            if (self.patch_attempts or not self.write_commit
                    or raw != {"sha": self.write_commit, "force": False}
                    or raw["force"] is not False):
                raise ValueError("unexpected ref update")
            self.patch_attempts += 1
        else:
            raise ValueError("unexpected write route")

        request_headers = dict(headers)
        request_headers.update(Authorization="Bearer " + self.token)
        if method == "GET":
            request_headers.update({"Cache-Control": "no-cache, no-store", "Pragma": "no-cache"})
        response = self.sender(method, url, request_headers, body)
        if (method, path) == ("GET", "/git/commits/" + BASE) and response.status == 200:
            self.base_tree = json.loads(response.body)["tree"]["sha"]
        if (method, path) in {("POST", "/git/trees"), ("POST", "/git/commits")} and response.status == 201:
            sha = json.loads(response.body)["sha"]
            if not re.fullmatch(HEX, sha):
                raise ValueError("invalid SHA")
            if path == "/git/trees":
                self.write_tree = sha
            else:
                self.write_commit = sha
        return response


def check(condition, label):
    if not condition:
        raise RuntimeError(label)
    print("PASS " + label, flush=True)


def offline():
    calls = []
    def fake(method, url, headers, body):
        calls.append((method, url, headers, body))
        return HttpResponse(200, b"{}")
    t = Transport("synthetic-test-token", fake)
    t("GET", ORIGIN + "/git/ref/heads/" + SANDBOX, {}, None)
    check(calls[0][2]["Authorization"] == "Bearer synthetic-test-token", "one native credential added")
    for method, url, body in (
        ("GET", "https://example.com" + "/git/ref/heads/" + SANDBOX, None),
        ("GET", ORIGIN + "/git/ref/heads/main", None),
        ("PATCH", ORIGIN + "/git/refs/heads/main", b"{}"),
        ("PATCH", ORIGIN + "/git/refs/heads/" + SANDBOX, b'{"force":true}'),
    ):
        try:
            t(method, url, {}, body)
        except ValueError:
            continue
        raise RuntimeError("unsafe route accepted")
    check(len(calls) == 1, "unapproved origin, ref and force rejected before transport")



def offline_roundtrip():
    import base64
    fixture = {"history": [], "participant_policy": {"active": [], "excluded": []},
               "participant_policy_history": [], "plans": {"android": None, "astra": None,
               "gemini": None}, "version": 1}
    md = dict(checkpoints={}, dispatch_intents={}, intent_by_reservation={}, leases={},
              project_index={}, reservation_origins={"DOT-0001": "test"}, results={})
    blob = canonical(md)
    head, tree0, tree1, commit1 = BASE, "1" * 40, "2" * 40, "3" * 40
    blobs = {FIXTURE_BLOB: canonical(fixture), digest_blob(blob): blob}
    metadata_at = {tree0: digest_blob(blob)}
    def response(status, data):
        return HttpResponse(status, canonical(data))
    def fake(method, url, headers, body):
        nonlocal head
        if headers.get("Authorization") != "Bearer mock":
            raise RuntimeError("credential absent")
        path = url[len(ORIGIN):]
        if method == "GET":
            if path.startswith("/git/ref/"):
                return response(200, {"object": {"sha": head}})
            if path.startswith("/git/commits/"):
                sh = path.rsplit("/", 1)[1]
                return response(200, {"sha": sh, "tree": {"sha": tree0 if sh == BASE else tree1}})
            if path.startswith("/git/trees/"):
                sh = path.rsplit("/", 1)[1].split("?")[0]
                return response(200, {"sha": sh, "truncated": False, "tree": [
                    {"path": FIXTURE, "type": "blob", "sha": FIXTURE_BLOB},
                    {"path": METADATA, "type": "blob", "sha": metadata_at[sh]}]})
            sh = path.rsplit("/", 1)[1]
            return response(200, {"sha": sh, "encoding": "base64",
                                 "content": base64.b64encode(blobs[sh]).decode()})
        p = json.loads(body)
        if path == "/git/trees":
            if len(p["tree"]) != 1 or p["tree"][0]["path"] != METADATA:
                raise RuntimeError("fixture sent as mutation")
            new = p["tree"][0]["content"].encode()
            b = digest_blob(new)
            blobs[b] = new
            metadata_at[tree1] = b
            return response(201, {"sha": tree1})
        if path == "/git/commits":
            return response(201, {"sha": commit1})
        head = p["sha"]
        return response(200, {"object": {"sha": head}})
    check(digest_blob(canonical(fixture)) == FIXTURE_BLOB, "fixture bytes match pinned blob")
    run_roundtrip(Transport("mock", fake))

def live():
    if (os.getenv("GITHUB_REPOSITORY") != REPO or os.getenv("GITHUB_REF") != "refs/heads/dot/core-auth-10"
            or os.getenv("GITHUB_EVENT_NAME") != "push" or os.getenv("GITHUB_RUN_ATTEMPT") != "1"):
        raise RuntimeError("not the approved first isolated push")
    run_roundtrip(Transport(os.environ.pop("DOT_ACTIONS_TOKEN", "")))


def run_roundtrip(t):
    store = GitHubCASStore(*REPO.split("/"), t)
    before = store.load()
    check(before.revision == BASE, "authenticated sandbox GET at pinned base")
    check(digest_blob(canonical(before.value["reservations_v7"])) == FIXTURE_BLOB,
          "read-only test fixture matches its immutable blob")
    try:
        store.compare_and_swap(BASE, before.value, precondition=lambda state: None)
    except UnsupportedLeaseBoundWrite:
        pass
    else:
        raise RuntimeError("lease-bound write unexpectedly permitted")

    proposed = copy.deepcopy(before.value)
    if MARKER in proposed["reservation_origins"]:
        raise RuntimeError("marker already present")
    proposed["reservation_origins"][MARKER] = VALUE
    t.metadata_bytes = canonical({k: v for k, v in proposed.items() if k != "reservations_v7"})
    check(store.compare_and_swap(BASE, proposed), "authenticated bounded CAS")
    after = store.load()
    check(after.revision == t.write_commit and after.value == proposed and t.get_after_patch >= 2,
          "fresh authenticated ref and immutable blob GET match written content")
    check(not store.compare_and_swap(BASE, proposed) and t.patch_attempts == 1
          and t.tree_attempts == 1 and t.commit_attempts == 1,
          "stale replay did not create a second mutation")
    print("SANDBOX_HEAD " + after.revision, flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--offline"]:
        offline()
        print("BEGIN MOCK ROUNDTRIP (no network)", flush=True)
        offline_roundtrip()
        print("END MOCK ROUNDTRIP", flush=True)
    elif sys.argv[1:]:
        sys.exit(2)
    else:
        try:
            live()
        except Exception as exc:
            # Adapter status-only errors are safe; never print URLs, response bodies or tokens.
            if re.fullmatch(r"[^:\n]{1,90}: HTTP [1-5][0-9]{2}", str(exc)):
                print("PROBE ERROR " + str(exc), flush=True)
            else:
                print("PROBE ERROR " + type(exc).__name__, flush=True)
            sys.exit(1)
