"""GitHub Git Data API adapter for the isolated coordinator pilot."""

from __future__ import annotations

import base64
import copy
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping
from urllib.parse import quote

from core import InvalidState, Snapshot, validate_state, validate_v7


SANDBOX_REF = "engie/coordinator-cas-sandbox"
V7_FIXTURE_PATH = "docs/chat-history/reservations-v7.json"
METADATA_PATH = "coordinator-pilot/sandbox-metadata.json"
_METADATA_KEYS = {
    "reservation_origins",
    "dispatch_intents",
    "intent_by_reservation",
    "leases",
    "checkpoints",
    "project_index",
    "results",
}
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_URL_TIMEOUT_SECONDS = 30
_MAX_ANCESTRY_COMMITS = 1000


class GitHubStoreError(Exception):
    """Базова помилка адаптера GitHub."""


class GitHubAPIError(GitHubStoreError):
    pass


class InvalidRepositoryState(GitHubStoreError):
    pass


class UnsupportedLeaseBoundWrite(GitHubStoreError):
    pass


class UnknownRefUpdateOutcome(GitHubStoreError):
    pass


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: bytes


HttpTransport = Callable[
    [str, str, Mapping[str, str], bytes | None],
    HttpResponse,
]


def urllib_transport(
    method: str,
    url: str,
    headers: Mapping[str, str],
    body: bytes | None,
) -> HttpResponse:
    """Виконує один запит через urllib; заголовки автентифікації додає викликач."""
    request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        with urllib.request.urlopen(request, timeout=_URL_TIMEOUT_SECONDS) as response:
            return HttpResponse(response.status, response.read())
    except urllib.error.HTTPError as response:
        return HttpResponse(response.code, response.read())


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise InvalidRepositoryState(f"Повторний ключ JSON: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise InvalidRepositoryState(f"Недійсна константа JSON: {value}")


def _parse_json(body: bytes, context: str) -> dict[str, Any]:
    try:
        value = json.loads(
            body.decode("utf-8", "strict"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise GitHubAPIError(f"Недійсна JSON-відповідь ({context})") from exc
    if not isinstance(value, dict):
        raise GitHubAPIError(f"Очікувався JSON-об'єкт ({context})")
    return value


def _validate_sha(value: Any, context: str) -> str:
    if not isinstance(value, str) or not _SHA_RE.fullmatch(value):
        raise GitHubAPIError(f"Недійсний SHA Git-об'єкта ({context})")
    return value


def _safe_git_path(path: str) -> str:
    if (
        not isinstance(path, str)
        or not path
        or path.startswith("/")
        or "\\" in path
        or any(part in {"", ".", ".."} for part in path.split("/"))
        or any(ord(char) < 32 for char in path)
    ):
        raise ValueError(f"Небезпечний шлях у сховищі: {path!r}")
    return path


class GitHubCASStore:
    """Обмежене CAS-сховище, закріплене за тестовою гілкою."""

    def __init__(
        self,
        owner: str,
        repo: str,
        transport: HttpTransport,
        *,
        ref: str = SANDBOX_REF,
        v7_path: str = V7_FIXTURE_PATH,
        metadata_path: str = METADATA_PATH,
        api_url: str = "https://api.github.com",
    ):
        if ref != SANDBOX_REF:
            raise ValueError(f"Дозволено лише окремий тестовий ref: {SANDBOX_REF}")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner) or not re.fullmatch(
            r"[A-Za-z0-9_.-]+", repo
        ):
            raise ValueError("Недійсне ім'я власника або сховища GitHub")
        self.v7_path = _safe_git_path(v7_path)
        self.metadata_path = _safe_git_path(metadata_path)
        if self.v7_path != V7_FIXTURE_PATH or self.metadata_path != METADATA_PATH:
            raise ValueError("Дозволені лише фіксовані шляхи тестового сховища")
        if (
            self.v7_path == self.metadata_path
            or self.v7_path.startswith(self.metadata_path + "/")
            or self.metadata_path.startswith(self.v7_path + "/")
        ):
            raise ValueError("Файл V7 і метадані мають мати різні шляхи")
        self.ref = ref
        self.transport = transport
        self.api_url = api_url.rstrip("/")
        self.repo_url = f"{self.api_url}/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"

    def _request(
        self,
        method: str,
        endpoint: str,
        payload: Mapping[str, Any] | None = None,
    ) -> HttpResponse:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = _canonical(payload)
        return self.transport(
            method,
            f"{self.repo_url}{endpoint}",
            headers,
            body,
        )

    @staticmethod
    def _expect(response: HttpResponse, status: int, context: str) -> dict[str, Any]:
        if response.status != status:
            raise GitHubAPIError(f"{context}: HTTP {response.status}")
        return _parse_json(response.body, context)

    def _ref_head(self) -> str:
        path = quote(self.ref, safe="/")
        response = self._request("GET", f"/git/ref/heads/{path}")
        value = self._expect(response, 200, "read sandbox ref")
        obj = value.get("object")
        if not isinstance(obj, dict):
            raise GitHubAPIError("У відповіді тестового ref відсутній об'єкт")
        return _validate_sha(obj.get("sha"), "sandbox ref")

    def _commit_tree(self, commit_sha: str) -> str:
        response = self._request("GET", f"/git/commits/{quote(commit_sha, safe='')}")
        value = self._expect(response, 200, "read immutable commit")
        if _validate_sha(value.get("sha"), "commit") != commit_sha:
            raise GitHubAPIError("GitHub повернув інший незмінний commit")
        tree = value.get("tree")
        if not isinstance(tree, dict):
            raise GitHubAPIError("У відповіді commit відсутнє дерево")
        return _validate_sha(tree.get("sha"), "commit tree")

    def _commit_parents(self, commit_sha: str) -> list[str]:
        response = self._request("GET", f"/git/commits/{quote(commit_sha, safe='')}")
        value = self._expect(response, 200, "read commit ancestry")
        if _validate_sha(value.get("sha"), "commit ancestry") != commit_sha:
            raise GitHubAPIError("GitHub повернув інший commit під час перевірки ancestry")
        parents = value.get("parents")
        if not isinstance(parents, list):
            raise GitHubAPIError("У відповіді commit відсутні батьківські commits")
        result = []
        for parent in parents:
            if not isinstance(parent, dict):
                raise GitHubAPIError("Некоректний батьківський commit")
            result.append(_validate_sha(parent.get("sha"), "commit parent"))
        return result

    def _is_ancestor(self, ancestor: str, descendant: str) -> bool:
        pending = [descendant]
        visited: set[str] = set()
        while pending:
            current = pending.pop()
            if current == ancestor:
                return True
            if current in visited:
                continue
            if len(visited) >= _MAX_ANCESTRY_COMMITS:
                raise GitHubAPIError("Перевищено межу перевірки ancestry commit")
            visited.add(current)
            pending.extend(self._commit_parents(current))
        return False

    def _tree_entries(self, tree_sha: str) -> dict[str, dict[str, Any]]:
        response = self._request(
            "GET",
            f"/git/trees/{quote(tree_sha, safe='')}?recursive=1",
        )
        value = self._expect(response, 200, "read immutable tree")
        if _validate_sha(value.get("sha"), "tree") != tree_sha:
            raise GitHubAPIError("GitHub повернув інше незмінне дерево")
        if value.get("truncated") is not False:
            raise GitHubAPIError("Відмова від читання неповного дерева Git")
        entries = value.get("tree")
        if not isinstance(entries, list):
            raise GitHubAPIError("У відповіді дерева Git відсутні записи")
        result: dict[str, dict[str, Any]] = {}
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                raise GitHubAPIError("Некоректний запис дерева Git")
            if entry["path"] in result:
                raise GitHubAPIError("Повторний шлях у дереві Git")
            result[entry["path"]] = entry
        return result

    def _blob(self, entry: dict[str, Any], path: str) -> bytes:
        if entry.get("type") != "blob":
            raise InvalidRepositoryState(f"За шляхом {path} очікувався файл")
        sha = _validate_sha(entry.get("sha"), f"tree entry {path}")
        response = self._request("GET", f"/git/blobs/{quote(sha, safe='')}")
        value = self._expect(response, 200, f"read blob {path}")
        if _validate_sha(value.get("sha"), f"blob {path}") != sha:
            raise GitHubAPIError(f"GitHub повернув інший blob для {path}")
        if value.get("encoding") != "base64" or not isinstance(
            value.get("content"), str
        ):
            raise GitHubAPIError(f"Непідтримуване кодування blob для {path}")
        try:
            content = value["content"].encode("ascii", "strict")
            content = content.translate(None, b" \t\n\r\v\f")
            return base64.b64decode(content, validate=True)
        except (ValueError, UnicodeError) as exc:
            raise GitHubAPIError(f"Недійсний base64 blob для {path}") from exc

    def _snapshot_at(self, commit_sha: str) -> Snapshot:
        tree_sha = self._commit_tree(commit_sha)
        entries = self._tree_entries(tree_sha)
        v7_entry = entries.get(self.v7_path)
        metadata_entry = entries.get(self.metadata_path)
        if v7_entry is None or metadata_entry is None:
            raise InvalidRepositoryState("Відсутній файл V7 або окремий blob метаданих")

        v7 = _parse_json(self._blob(v7_entry, self.v7_path), self.v7_path)
        metadata = _parse_json(
            self._blob(metadata_entry, self.metadata_path), self.metadata_path
        )
        validate_v7(v7)
        if set(metadata) != _METADATA_KEYS:
            raise InvalidRepositoryState("Ключі метаданих не відповідають схемі координатора")
        state = {"reservations_v7": v7, **metadata}
        try:
            validate_state(state)
        except InvalidState as exc:
            raise InvalidRepositoryState("Стан координатора не пройшов перевірку") from exc
        return Snapshot(commit_sha, state)

    def load(self) -> Snapshot:
        """Read one ref head, then resolve all data solely by its immutable commit."""
        return self._snapshot_at(self._ref_head())

    def compare_and_swap(
        self,
        expected_revision: str,
        replacement: Mapping[str, Any],
        *,
        precondition: Callable[[Mapping[str, Any]], None] | None = None,
    ) -> bool:
        if precondition is not None:
            raise UnsupportedLeaseBoundWrite(
                "Віддалене оновлення ref не може атомарно перевірити часову "
                "передумову оренди координатора"
            )
        expected_revision = _validate_sha(expected_revision, "expected revision")
        candidate = copy.deepcopy(dict(replacement))
        validate_state(candidate)

        # Не створювати Git-об'єкти, якщо батьківський commit уже застарів.
        if self._ref_head() != expected_revision:
            return False

        base_tree = self._commit_tree(expected_revision)
        v7 = candidate["reservations_v7"]
        metadata = {
            key: value for key, value in candidate.items() if key != "reservations_v7"
        }
        tree_payload = {
            "base_tree": base_tree,
            "tree": [
                {
                    "path": self.v7_path,
                    "mode": "100644",
                    "type": "blob",
                    "content": _canonical(v7).decode("utf-8"),
                },
                {
                    "path": self.metadata_path,
                    "mode": "100644",
                    "type": "blob",
                    "content": _canonical(metadata).decode("utf-8"),
                },
            ],
        }
        tree_response = self._request("POST", "/git/trees", tree_payload)
        tree_value = self._expect(tree_response, 201, "create sandbox tree")
        tree_sha = _validate_sha(tree_value.get("sha"), "created tree")

        commit_response = self._request(
            "POST",
            "/git/commits",
            {
                "message": "Оновити ізольований стан координатора",
                "tree": tree_sha,
                "parents": [expected_revision],
            },
        )
        commit_value = self._expect(commit_response, 201, "create sandbox commit")
        new_commit = _validate_sha(commit_value.get("sha"), "created commit")

        ref_endpoint = f"/git/refs/heads/{quote(self.ref, safe='/')}"
        try:
            update = self._request(
                "PATCH",
                ref_endpoint,
                {"sha": new_commit, "force": False},
            )
        except (OSError, TimeoutError, urllib.error.URLError):
            return self._verify_update_head(new_commit)

        if update.status == 200:
            return self._verify_update_head(new_commit)
        if update.status in {409, 422}:
            try:
                head = self._ref_head()
                if head == new_commit or self._is_ancestor(new_commit, head):
                    return True
            except (
                GitHubStoreError,
                OSError,
                TimeoutError,
                urllib.error.URLError,
            ) as exc:
                raise UnknownRefUpdateOutcome(
                    "Не вдалося встановити результат оновлення тестового ref"
                ) from exc
            return False
        if update.status == 408 or update.status >= 500:
            return self._verify_update_head(new_commit)
        raise GitHubAPIError(f"Не вдалося оновити тестовий ref: HTTP {update.status}")

    def _verify_update_head(self, expected_head: str) -> bool:
        """Verify success, or fail closed when the ref's update outcome is unknown."""
        try:
            head = self._ref_head()
            if head == expected_head:
                return True
            if self._is_ancestor(expected_head, head):
                return True
        except (
            GitHubStoreError,
            OSError,
            TimeoutError,
            urllib.error.URLError,
        ) as exc:
            raise UnknownRefUpdateOutcome(
                "Не вдалося встановити результат оновлення тестового ref"
            ) from exc
        raise UnknownRefUpdateOutcome(
            "Тестовий ref змінився, але новий commit не доведено в його ancestry"
        )
