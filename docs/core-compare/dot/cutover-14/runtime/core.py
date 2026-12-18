"""Ізольоване ядро координаційного пілота без зовнішніх викликів."""

from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol
from contextlib import contextmanager


V7_LEGACY_SLOTS = frozenset({"android", "astra", "gemini"})
V7_DOT_PILOT_SLOTS = V7_LEGACY_SLOTS | {"dot"}

V7_KEYS = {
    "version",
    "plans",
    "history",
    "participant_policy",
    "participant_policy_history",
}
PILOT_KEYS = {
    "reservations_v7",
    "reservation_origins",
    "dispatch_intents",
    "intent_by_reservation",
    "leases",
    "checkpoints",
    "project_index",
    "results",
}


class CoordinatorError(Exception):
    """Базова помилка безпечної координації."""


class InvalidState(CoordinatorError):
    pass


class ReservationConflict(CoordinatorError):
    pass


class StorageConflict(CoordinatorError):
    pass


class DispatchNeedsReconciliation(CoordinatorError):
    pass


class DispatchAmbiguous(CoordinatorError):
    def __init__(self, intent_id: str):
        super().__init__(f"Запуск невизначений; потрібна звірка наміру {intent_id}")
        self.intent_id = intent_id


class LeaseHeld(CoordinatorError):
    pass


class StaleLease(CoordinatorError):
    pass


class ReviewRejected(CoordinatorError):
    pass


@dataclass(frozen=True)
class Snapshot:
    revision: str
    value: dict[str, Any]


class AtomicCASStore(Protocol):
    def load(self) -> Snapshot: ...

    def compare_and_swap(
        self,
        expected_revision: str,
        replacement: Mapping[str, Any],
        *,
        precondition: Callable[[Mapping[str, Any]], None] | None = None,
    ) -> bool: ...


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _revision(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise InvalidState(f"Повторний ключ JSON: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise InvalidState(f"Недійсна константа JSON: {value}")


def _load_json(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8", errors="strict")
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InvalidState(f"Не вдалося прочитати коректний JSON: {path}") from exc


def _validate_utf8_json(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, (bool, int, float)):
        if isinstance(value, float) and not (-float("inf") < value < float("inf")):
            raise InvalidState(f"Некінцеве число заборонено: {path}")
        return
    if isinstance(value, str):
        try:
            value.encode("utf-8", "strict")
        except UnicodeEncodeError as exc:
            raise InvalidState(f"Недійсний UTF-8: {path}") from exc
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_utf8_json(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise InvalidState(f"Ключ JSON має бути рядком: {path}")
            _validate_utf8_json(key, f"{path}.<key>")
            _validate_utf8_json(item, f"{path}.{key}")
        return
    raise InvalidState(f"Недійсний тип JSON: {path}")


def validate_v7(document: Mapping[str, Any]) -> None:
    _validate_utf8_json(document)
    if set(document) != V7_KEYS or document.get("version") != 1:
        raise InvalidState("Несумісна схема reservations-v7.json")
    plans = document.get("plans")
    if not isinstance(plans, dict) or frozenset(plans) not in {
        V7_LEGACY_SLOTS, V7_DOT_PILOT_SLOTS,
    }:
        raise InvalidState("Несподівана структура слотів V7")
    if not isinstance(document.get("history"), list):
        raise InvalidState("V7 history має бути списком")
    if not isinstance(document.get("participant_policy"), dict):
        raise InvalidState("V7 participant_policy має бути об'єктом")
    policy = document["participant_policy"]
    if any(
        not isinstance(policy.get(key), list)
        or any(not isinstance(owner, str) for owner in policy[key])
        for key in ("active", "excluded")
    ) or (
        "authorized_pending_quota" in policy
        and (
            not isinstance(policy["authorized_pending_quota"], list)
            or any(
                not isinstance(owner, str)
                for owner in policy["authorized_pending_quota"]
            )
        )
    ):
        raise InvalidState("Некоректний список учасників політики V7")
    if not isinstance(document.get("participant_policy_history"), list):
        raise InvalidState("V7 participant_policy_history має бути списком")
    if any(not isinstance(entry, dict) for entry in document["history"]):
        raise InvalidState("V7 history має містити лише об'єкти")
    for owner, plan in plans.items():
        if plan is not None:
            if (
                not isinstance(plan, dict)
                or plan.get("owner") != owner
                or not isinstance(plan.get("id"), str)
                or not isinstance(plan.get("status"), str)
                or not isinstance(plan.get("started_at"), str)
                or not isinstance(plan.get("tasks"), list)
                or any(not isinstance(task, str) for task in plan["tasks"])
                or not isinstance(plan.get("scope"), str)
            ):
                raise InvalidState(f"Некоректний слот V7: {owner}")


def migrate_v7_for_dot_pilot(document: dict[str, Any]) -> dict[str, Any]:
    """Return a validated copy for the explicitly authorized isolated Dot pilot.

    This does not read or write files, reinterpret history, or alter a conflicting
    existing policy. Normal reservation checks still control use of the slot.
    """
    validate_v7(document)
    migrated = copy.deepcopy(document)
    plans, policy = migrated["plans"], migrated["participant_policy"]
    if "dot" in policy["excluded"]:
        raise ReservationConflict("Явна заборона політики для dot")
    if "dot" in plans:
        if "dot" not in policy["active"]:
            raise ReservationConflict("Існуючий слот dot не має явного дозволу")
        return migrated
    if "dot" in policy["active"] or "dot" in policy.get("authorized_pending_quota", []):
        raise ReservationConflict("Неповний попередній дозвіл dot потребує ручної звірки")
    plans["dot"] = None
    policy["active"].append("dot")
    validate_v7(migrated)
    return migrated


def _reservation_refs(document: Mapping[str, Any]) -> dict[str, str]:
    refs: dict[str, str] = {}
    plans = document["plans"]
    for owner, plan in plans.items():
        if plan is not None:
            plan_id = plan.get("id")
            if plan_id in refs:
                raise InvalidState(f"Повторний ідентифікатор плану: {plan_id}")
            refs[plan_id] = owner
    for plan in document["history"]:
        if isinstance(plan, dict) and isinstance(plan.get("id"), str):
            plan_id = plan["id"]
            if plan_id in refs:
                raise InvalidState(f"Повторний ідентифікатор плану: {plan_id}")
            refs[plan_id] = str(plan.get("owner", ""))
    return refs


def _active_reservation_refs(document: Mapping[str, Any]) -> dict[str, str]:
    return {
        plan["id"]: owner
        for owner, plan in document["plans"].items()
        if plan is not None
    }


def _scopes_overlap(left: str, right: str) -> bool:
    left_keys = _scope_keys(left)
    right_keys = _scope_keys(right)
    for left_key in left_keys:
        for right_key in right_keys:
            left_parts = left_key.split("/")
            right_parts = right_key.split("/")
            shared = min(len(left_parts), len(right_parts))
            if all(
                left_parts[index] == right_parts[index]
                or left_parts[index] == "*"
                or right_parts[index] == "*"
                for index in range(shared)
            ):
                return True
    return False


def _scope_keys(scope: str) -> list[str]:
    keys = re.findall(
        r"(?<![\w.-])(?:[\w.-]+/)+[\w.*-]+/?", scope, flags=re.UNICODE
    )
    canonical = sorted({"".join(key.casefold().split()).strip("/") for key in keys})
    if not canonical:
        raise ValueError("Scope має містити канонічний шлях-ключ")
    return canonical


def _valid_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value.lower())
    )


def validate_state(state: Mapping[str, Any]) -> None:
    _validate_utf8_json(state)
    if set(state) != PILOT_KEYS:
        raise InvalidState("Некоректна структура локального стану пілота")
    reservations = state["reservations_v7"]
    validate_v7(reservations)
    refs = _reservation_refs(reservations)
    intents = state["dispatch_intents"]
    by_reservation = state["intent_by_reservation"]
    leases = state["leases"]
    checkpoints = state["checkpoints"]
    project_index = state["project_index"]
    results = state["results"]
    origins = state["reservation_origins"]
    if not all(
        isinstance(value, dict)
        for value in (
            origins,
            intents,
            by_reservation,
            leases,
            checkpoints,
            project_index,
            results,
        )
    ):
        raise InvalidState("Метадані пілота мають бути об'єктами")
    if any(
        not isinstance(plan_id, str)
        or not isinstance(source, str)
        or not plan_id.strip()
        or not source.strip()
        for plan_id, source in origins.items()
    ):
        raise InvalidState("Некоректне походження резервування")

    for plan_id, intent_id in by_reservation.items():
        if plan_id not in refs or intent_id not in intents:
            raise InvalidState("Намір dispatch посилається на невідомий план")
        if intents[intent_id].get("plan_id") != plan_id:
            raise InvalidState("Зворотне посилання наміру не збігається")
    for intent_id, intent in intents.items():
        if (
            not isinstance(intent, dict)
            or intent.get("plan_id") not in refs
            or not isinstance(intent_id, str)
            or not isinstance(intent.get("created_at"), (int, float))
            or isinstance(intent.get("created_at"), bool)
            or intent.get("state")
            not in {
                "prepared",
                "in_flight",
                "dispatched",
                "ambiguous",
                "blocked",
                "reconciled_not_found",
                "cancelled",
            }
        ):
            raise InvalidState(f"Некоректний намір dispatch: {intent_id}")
        if intent["state"] == "dispatched" and (
            not isinstance(intent.get("run_ref"), str)
            or not intent["run_ref"].strip()
        ):
            raise InvalidState(f"Підтверджений намір не має посилання: {intent_id}")
        if "dispatch_exit_proof_ref" in intent and (
            intent["state"] not in {"dispatched", "blocked"}
            or not isinstance(intent["dispatch_exit_proof_ref"], str)
            or not intent["dispatch_exit_proof_ref"].strip()
        ):
            raise InvalidState(f"Некоректний доказ завершення диспетчера: {intent_id}")
        if "conflict_evidence" in intent and (
            not isinstance(intent["conflict_evidence"], list)
            or any(not isinstance(item, dict) for item in intent["conflict_evidence"])
        ):
            raise InvalidState(f"Некоректні докази конфлікту: {intent_id}")
    for plan_id, lease in leases.items():
        if (
            plan_id not in refs
            or not isinstance(lease, dict)
            or not isinstance(lease.get("fence"), int)
            or isinstance(lease.get("fence"), bool)
            or lease["fence"] < 1
            or not isinstance(lease.get("worker_id"), str)
            or not lease["worker_id"].strip()
            or not isinstance(lease.get("expires_at"), (int, float))
            or isinstance(lease.get("expires_at"), bool)
        ):
            raise InvalidState("Некоректна оренда працівника")
    for checkpoint_id, checkpoint in checkpoints.items():
        if not isinstance(checkpoint, dict) or "status" in checkpoint:
            raise InvalidState(f"Контрольна точка дублює статус: {checkpoint_id}")
        ref = checkpoint.get("reservation_ref")
        if (
            not isinstance(ref, dict)
            or set(ref) != {"owner", "plan_id"}
            or refs.get(ref.get("plan_id")) != ref.get("owner")
        ):
            raise InvalidState("Контрольна точка не посилається на резервування V7")
    for project, checkpoint_ids in project_index.items():
        if (
            not isinstance(project, str)
            or not project.strip()
            or not isinstance(checkpoint_ids, list)
            or any(
                not isinstance(checkpoint_id, str)
                or checkpoint_id not in checkpoints
                for checkpoint_id in checkpoint_ids
            )
        ):
            raise InvalidState(f"Індекс проєкту {project} має биті посилання")
    for plan_id, result in results.items():
        if (
            plan_id not in refs
            or not isinstance(result, dict)
            or not isinstance(result.get("result_ref"), str)
            or not result["result_ref"].strip()
            or not isinstance(result.get("author"), str)
            or not result["author"].strip()
            or not isinstance(result.get("reviewer"), str)
            or not result["reviewer"].strip()
            or not isinstance(result.get("fence"), int)
            or isinstance(result.get("fence"), bool)
            or not _valid_sha256(result.get("content_sha256"))
            or not _valid_sha256(result.get("review_evidence_sha256"))
            or not isinstance(result.get("review_evidence_ref"), str)
            or not result["review_evidence_ref"].strip()
            or not isinstance(result.get("intent_id"), str)
        ):
            raise InvalidState("Результат не посилається на резервування")
        if result["author"] == result["reviewer"]:
            raise InvalidState("Результат має однакового автора й рецензента")
        lease = leases.get(plan_id)
        if lease is not None and (
            lease["fence"] != result["fence"]
            or result.get("worker_id") not in {None, lease["worker_id"]}
        ):
            raise InvalidState("Результат не прив'язано до чинної оренди")
        intent_id = result["intent_id"]
        intent = intents.get(intent_id)
        if (
            intent is None
            or intent.get("plan_id") != plan_id
            or intent.get("state") not in {"dispatched", "blocked"}
            or intent.get("run_ref") != result["result_ref"]
        ):
            raise InvalidState("Результат не прив'язано до наміру dispatch")
        author_identity = result.get("author_identity")
        reviewer_identity = result.get("reviewer_identity")
        if (
            not isinstance(author_identity, str)
            or not author_identity.strip()
            or not isinstance(reviewer_identity, str)
            or not reviewer_identity.strip()
            or author_identity == reviewer_identity
        ):
            raise InvalidState("Некоректні ідентичності автора або рецензента")


def _initial_state(reservations: Mapping[str, Any]) -> dict[str, Any]:
    validate_v7(reservations)
    return {
        "reservations_v7": copy.deepcopy(dict(reservations)),
        "reservation_origins": {},
        "dispatch_intents": {},
        "intent_by_reservation": {},
        "leases": {},
        "checkpoints": {},
        "project_index": {},
        "results": {},
    }


class LocalFileBackend:
    """Локальний CAS для тестів із блокуванням потоків і Linux-процесів."""

    _locks_guard = threading.Lock()
    _locks: dict[str, threading.RLock] = {}

    def __init__(self, state_path: str | os.PathLike[str]):
        self.path = Path(state_path)
        key = str(self.path.resolve())
        self.sidecar = self.path.with_name(f"{self.path.name}.lock")
        with self._locks_guard:
            self._lock = self._locks.setdefault(key, threading.RLock())

    @contextmanager
    def _exclusive(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            fd = os.open(self.sidecar, os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    @classmethod
    def from_fixture(
        cls,
        fixture_path: str | os.PathLike[str],
        state_path: str | os.PathLike[str],
    ) -> "LocalFileBackend":
        fixture = _load_json(Path(fixture_path))
        backend = cls(state_path)
        if not backend.path.exists():
            backend._write_initial(_initial_state(fixture))
        return backend

    def _write_initial(self, state: dict[str, Any]) -> None:
        validate_state(state)
        with self._exclusive():
            if self.path.exists():
                return
            self._atomic_write(state)

    def _atomic_write(self, value: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent
        )
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(_canonical(value))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, self.path)
            directory_fd = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except BaseException:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
            raise

    def load(self) -> Snapshot:
        with self._exclusive():
            value = _load_json(self.path)
            validate_state(value)
            return Snapshot(_revision(value), value)

    def compare_and_swap(
        self,
        expected_revision: str,
        replacement: Mapping[str, Any],
        *,
        precondition: Callable[[Mapping[str, Any]], None] | None = None,
    ) -> bool:
        candidate = copy.deepcopy(dict(replacement))
        validate_state(candidate)
        with self._exclusive():
            current = _load_json(self.path)
            if _revision(current) != expected_revision:
                return False
            if precondition is not None:
                precondition(current)
            self._atomic_write(candidate)
            return True


class Coordinator:
    def __init__(
        self,
        store: AtomicCASStore,
        *,
        clock: Callable[[], float] = time.time,
        conflict_retries: int = 64,
        review_verifier: Callable[[Mapping[str, Any]], bool] | None = None,
        cancellation_verifier: Callable[[Mapping[str, Any]], bool] | None = None,
        dispatch_exit_verifier: Callable[[Mapping[str, Any]], bool] | None = None,
    ):
        self.store = store
        self.clock = clock
        self.review_verifier = review_verifier
        self.cancellation_verifier = cancellation_verifier
        self.dispatch_exit_verifier = dispatch_exit_verifier
        if conflict_retries < 1:
            raise ValueError("conflict_retries має бути додатним")
        self.conflict_retries = conflict_retries

    def _change(
        self,
        operation: Callable[[dict[str, Any]], Any],
        *,
        precondition: Callable[[Mapping[str, Any]], None] | None = None,
    ) -> Any:
        for attempt in range(self.conflict_retries):
            snapshot = self.store.load()
            candidate = copy.deepcopy(snapshot.value)
            result = operation(candidate)
            validate_state(candidate)
            if self.store.compare_and_swap(
                snapshot.revision, candidate, precondition=precondition
            ):
                return result
            if attempt + 1 < self.conflict_retries:
                time.sleep(min(0.01, 0.0001 * (attempt + 1)))
        raise StorageConflict("Вичерпано повтори CAS після конфліктів")

    def _lease_precondition(
        self, plan_id: str, worker_id: str, fence: int
    ) -> Callable[[Mapping[str, Any]], None]:
        def check(state: Mapping[str, Any]) -> None:
            lease = state["leases"].get(plan_id)
            if (
                lease is None
                or lease["worker_id"] != worker_id
                or lease["fence"] != fence
                or lease["expires_at"] <= self.clock()
            ):
                raise StaleLease("Оренда спливла до commit CAS")

        return check

    def validate(self) -> None:
        validate_state(self.store.load().value)

    def reserve(
        self,
        owner: str,
        plan_id: str,
        scope: str,
        tasks: list[str],
        *,
        source: str,
        started_at: str,
    ) -> dict[str, Any]:
        if not all(
            isinstance(value, str) and value.strip()
            for value in (owner, plan_id, scope, source, started_at)
        ):
            raise ValueError("Потрібні непорожні owner, plan_id, scope, source і started_at")
        if not isinstance(tasks, list) or not 1 <= len(tasks) <= 10 or any(
            not isinstance(task, str) or not task.strip() for task in tasks
        ):
            raise ValueError("План має містити від одного до десяти непорожніх завдань")
        _scope_keys(scope)

        def mutate(state: dict[str, Any]) -> dict[str, Any]:
            reservations = state["reservations_v7"]
            if owner not in reservations["plans"]:
                raise ReservationConflict(f"Немає слота V7 для {owner}")
            policy = reservations["participant_policy"]
            if (
                owner in policy.get("excluded", [])
                or owner
                not in set(policy.get("active", []))
                | set(policy.get("authorized_pending_quota", []))
            ):
                raise ReservationConflict(f"Учасник не дозволений політикою V7: {owner}")
            if reservations["plans"][owner] is not None:
                raise ReservationConflict(f"Слот {owner} вже зайнятий")
            for other_owner, other_plan in reservations["plans"].items():
                if (
                    other_plan is not None
                    and other_owner != owner
                    and _scopes_overlap(scope, other_plan["scope"])
                ):
                    raise ReservationConflict(
                        f"Область перетинається з активним планом {other_plan['id']}"
                    )
            if plan_id in _reservation_refs(reservations):
                raise ReservationConflict(f"Ідентифікатор плану вже існує: {plan_id}")
            plan = {
                "id": plan_id,
                "owner": owner,
                "status": "ПРАЦЮЄ",
                "started_at": started_at,
                "tasks": list(tasks),
                "scope": scope,
            }
            reservations["plans"][owner] = plan
            state.setdefault("reservation_origins", {})[plan_id] = source
            return copy.deepcopy(plan)

        # Походження є метаданими пілота, поза документом V7.
        return self._change(mutate)

    def prepare_dispatch(self, plan_id: str) -> tuple[str, bool]:
        intent_id = str(uuid.uuid4())

        def mutate(state: dict[str, Any]) -> tuple[str, bool]:
            refs = _active_reservation_refs(state["reservations_v7"])
            if plan_id not in refs:
                raise ReservationConflict(f"Невідоме резервування: {plan_id}")
            existing = state["intent_by_reservation"].get(plan_id)
            if existing is not None:
                return existing, False
            state["dispatch_intents"][intent_id] = {
                "plan_id": plan_id,
                "state": "prepared",
                "created_at": self.clock(),
            }
            state["intent_by_reservation"][plan_id] = intent_id
            return intent_id, True

        return self._change(mutate)

    def dispatch_once(
        self, plan_id: str, effect: Callable[[str], str]
    ) -> tuple[str, str]:
        intent_id, created = self.prepare_dispatch(plan_id)
        if not created:
            raise DispatchNeedsReconciliation(
                f"Намір {intent_id} вже існує; повторний запуск заборонений"
            )
        self._set_intent_state(intent_id, "in_flight")
        try:
            run_ref = effect(intent_id)
            if not isinstance(run_ref, str) or not run_ref.strip():
                raise ValueError("Зовнішній виклик не повернув перевірюване посилання")
        except Exception as exc:
            try:
                self._set_intent_state(intent_id, "ambiguous")
            except CoordinatorError:
                pass
            raise DispatchAmbiguous(intent_id) from exc
        try:
            self._mark_dispatched(intent_id, run_ref)
        except Exception as exc:
            self._record_conflicting_receipt(intent_id, run_ref)
            raise DispatchAmbiguous(intent_id) from exc
        return intent_id, run_ref

    def _set_intent_state(
        self, intent_id: str, new_state: str, **fields: Any
    ) -> None:
        def mutate(state: dict[str, Any]) -> None:
            intent = state["dispatch_intents"].get(intent_id)
            if intent is None:
                raise InvalidState(f"Невідомий намір: {intent_id}")
            current_state = intent["state"]
            if current_state in {
                "dispatched",
                "reconciled_not_found",
                "cancelled",
                "blocked",
            }:
                if current_state == new_state and all(
                    intent.get(key) == value for key, value in fields.items()
                ):
                    return
                raise DispatchNeedsReconciliation("Завершений намір не можна змінювати")
            if new_state == "dispatched" and intent.get("observed_run_ref") not in {
                None,
                fields.get("run_ref"),
            }:
                raise DispatchNeedsReconciliation(
                    "Receipt dispatch конфліктує зі звіреним запуском"
                )
            if new_state == "ambiguous" and intent.get("observed_run_ref"):
                raise DispatchNeedsReconciliation(
                    "Звірений позитивний receipt не можна звести до невизначеного стану"
                )
            if (
                "run_ref" in fields
                and intent.get("run_ref") not in {None, fields["run_ref"]}
            ):
                raise DispatchNeedsReconciliation("Посилання запуску конфліктує")
            if new_state == "dispatched":
                intent.pop("observed_run_ref", None)
            intent.update(fields)
            intent["state"] = new_state

        self._change(mutate)

    def _mark_dispatched(self, intent_id: str, run_ref: str) -> None:
        self._set_intent_state(intent_id, "dispatched", run_ref=run_ref)

    def _record_conflicting_receipt(self, intent_id: str, run_ref: str) -> None:
        def mutate(state: dict[str, Any]) -> None:
            intent = state["dispatch_intents"].get(intent_id)
            if intent is None:
                raise InvalidState(f"Невідомий намір: {intent_id}")
            entries = intent.setdefault("conflict_evidence", [])
            previous_ref = intent.get("observed_run_ref", intent.get("run_ref"))
            if previous_ref and previous_ref != run_ref:
                previous = {
                    "kind": "previous_positive_observation",
                    "run_ref": previous_ref,
                }
                if previous not in entries:
                    entries.append(previous)
            evidence = {"kind": "late_positive_receipt", "run_ref": run_ref}
            if evidence not in entries:
                entries.append(evidence)
            intent.pop("observed_run_ref", None)
            intent["state"] = "blocked"

        self._change(mutate)

    def reconcile(
        self,
        intent_id: str,
        observation: str,
        *,
        run_ref: str | None = None,
        authoritative_no_run: bool = False,
    ) -> str:
        if observation not in {"found", "not_found", "unknown"}:
            raise ValueError("Звірка має бути found, not_found або unknown")
        if observation == "found" and (
            not isinstance(run_ref, str) or not run_ref.strip()
        ):
            raise ValueError("Для знайденого запуску потрібне посилання")
        if observation == "not_found" and not authoritative_no_run:
            raise ReviewRejected("Відсутність у неповному переліку не доводить незапуск")

        target = {
            "found": "dispatched",
            "not_found": "reconciled_not_found",
            "unknown": "ambiguous",
        }[observation]
        fields = {"run_ref": run_ref} if run_ref else {}

        def mutate(state: dict[str, Any]) -> str:
            intent = state["dispatch_intents"].get(intent_id)
            if intent is None:
                raise InvalidState(f"Невідомий намір: {intent_id}")
            if intent["state"] == "dispatched":
                if observation == "found" and intent.get("run_ref") == run_ref:
                    return "dispatched"
                if observation == "found" and run_ref:
                    evidence = {
                        "kind": "conflicting_reconciliation_receipt",
                        "run_ref": run_ref,
                    }
                    entries = intent.setdefault("conflict_evidence", [])
                    if evidence not in entries:
                        entries.append(evidence)
                    intent["state"] = "blocked"
                    return "blocked"
                if observation == "not_found":
                    intent["no_run_evidence"] = {
                        "kind": "authoritative_no_run",
                        "observed_at": self.clock(),
                    }
                    intent["state"] = "blocked"
                    return "blocked"
                raise DispatchNeedsReconciliation(
                    "Підтверджений запуск не можна змінити"
                )
            if intent["state"] == "reconciled_not_found":
                if observation == "found" and run_ref:
                    evidence = {
                        "kind": "late_positive_receipt",
                        "run_ref": run_ref,
                    }
                    entries = intent.setdefault("conflict_evidence", [])
                    if evidence not in entries:
                        entries.append(evidence)
                    intent["state"] = "blocked"
                    return "blocked"
                if observation == "not_found":
                    return "reconciled_not_found"
                raise DispatchNeedsReconciliation(
                    "Підтверджену відсутність запуску не можна змінити"
                )
            if intent["state"] == "cancelled":
                if observation == "found" and run_ref:
                    evidence = {
                        "kind": "late_positive_receipt",
                        "run_ref": run_ref,
                    }
                    entries = intent.setdefault("conflict_evidence", [])
                    if evidence not in entries:
                        entries.append(evidence)
                    intent["state"] = "blocked"
                    return "blocked"
                raise DispatchNeedsReconciliation("Скасований намір є термінальним")
            if intent["state"] == "blocked":
                if observation == "found" and run_ref:
                    evidence = {
                        "kind": "late_positive_receipt",
                        "run_ref": run_ref,
                    }
                    entries = intent.setdefault("conflict_evidence", [])
                    if evidence not in entries:
                        entries.append(evidence)
                return "blocked"
            if intent["state"] == "in_flight":
                if observation == "found":
                    observed = intent.get("observed_run_ref")
                    if observed not in {None, run_ref}:
                        evidence = {
                            "kind": "conflicting_reconciliation_receipt",
                            "run_ref": run_ref,
                        }
                        entries = intent.setdefault("conflict_evidence", [])
                        if evidence not in entries:
                            entries.append(evidence)
                        intent["state"] = "blocked"
                        return "blocked"
                    intent["observed_run_ref"] = run_ref
                    return "in_flight"
                if observation == "unknown":
                    intent["uncertain_observation"] = True
                    return "ambiguous"
            if observation == "not_found" and intent.get("run_ref") is not None:
                raise DispatchNeedsReconciliation(
                    "Відоме посилання запуску суперечить відсутності"
                )
            if (
                observation == "found"
                and intent.get("run_ref") not in {None, run_ref}
            ):
                raise DispatchNeedsReconciliation("Знайдено конфліктне посилання запуску")
            if observation == "not_found":
                observed_ref = intent.get("observed_run_ref")
                if observed_ref:
                    evidence_list = intent.setdefault("conflict_evidence", [])
                    evidence = {
                        "kind": "previous_positive_observation",
                        "run_ref": observed_ref,
                    }
                    if evidence not in evidence_list:
                        evidence_list.append(evidence)
                evidence = {
                    "kind": "authoritative_no_run",
                    "observed_at": self.clock(),
                }
                if intent["state"] == "prepared":
                    intent["state"] = "reconciled_not_found"
                    intent["no_run_evidence"] = evidence
                    return "reconciled_not_found"
                intent["state"] = "blocked"
                intent["no_run_evidence"] = evidence
                return "blocked"
            intent.update(fields)
            intent["state"] = target
            return target

        return self._change(mutate)

    def cancel_intent(
        self,
        intent_id: str,
        *,
        authoritative_no_run: bool,
        no_live_dispatch: bool,
        proof_ref: str,
        _allow_in_flight: bool = False,
    ) -> str:
        self._verify_cancellation(
            intent_id,
            authoritative_no_run=authoritative_no_run,
            no_live_dispatch=no_live_dispatch,
            proof_ref=proof_ref,
        )

        def mutate(state: dict[str, Any]) -> str:
            return self._apply_verified_cancellation(
                state, intent_id, proof_ref, allow_in_flight=_allow_in_flight,
            )

        return self._change(mutate)

    def _verify_cancellation(
        self,
        intent_id: str,
        *,
        authoritative_no_run: bool,
        no_live_dispatch: bool,
        proof_ref: str,
    ) -> None:
        if (
            authoritative_no_run is not True
            or no_live_dispatch is not True
            or not isinstance(proof_ref, str)
            or not proof_ref.strip()
        ):
            raise ReviewRejected(
                "Скасування потребує авторитетного доказу відсутності та завершення dispatch"
            )
        if self.cancellation_verifier is None:
            raise ReviewRejected("Локальний verifier доказу скасування не налаштовано")
        cancellation_claim = {
            "intent_id": intent_id,
            "proof_ref": proof_ref,
            "authoritative_no_run": authoritative_no_run,
            "no_live_dispatch": no_live_dispatch,
        }
        try:
            verified = self.cancellation_verifier(cancellation_claim)
        except Exception as exc:
            raise ReviewRejected("Перевірка доказу скасування завершилася помилкою") from exc
        if verified is not True:
            raise ReviewRejected("Verifier не підтвердив доказ безпечного скасування")

    def _apply_verified_cancellation(
        self,
        state: dict[str, Any],
        intent_id: str,
        proof_ref: str,
        *,
        allow_in_flight: bool = False,
    ) -> str:
        intent = state["dispatch_intents"].get(intent_id)
        if intent is None:
            raise InvalidState(f"Невідомий намір: {intent_id}")
        if intent["state"] == "cancelled":
            if intent.get("cancellation_proof_ref") == proof_ref:
                return "duplicate"
            raise DispatchNeedsReconciliation("Доказ термінального скасування конфліктує")
        if intent["state"] not in {
            "prepared",
            "ambiguous",
            "reconciled_not_found",
            "in_flight",
        }:
            raise DispatchNeedsReconciliation(
                "Намір не можна скасувати, доки dispatch активний або заблокований"
            )
        if intent["state"] == "in_flight" and not allow_in_flight:
            raise DispatchNeedsReconciliation(
                "Активний dispatch потребує звірки до термінального скасування"
            )
        if intent.get("observed_run_ref") or intent.get("conflict_evidence"):
            raise DispatchNeedsReconciliation(
                "Конфліктні докази виключають термінальне скасування"
            )
        previous_state = intent["state"]
        if (
            previous_state == "reconciled_not_found"
            and intent.get("no_run_evidence", {}).get("kind")
            != "authoritative_no_run"
        ):
            raise DispatchNeedsReconciliation(
                "Термінальна відсутність не має авторитетного доказу"
            )
        if (
            previous_state == "in_flight"
            and intent.get("run_ref") is not None
        ):
            raise DispatchNeedsReconciliation(
                "Занедбаний dispatch уже має посилання на запуск"
            )
        intent["state"] = "cancelled"
        intent["cancellation_proof_ref"] = proof_ref
        if intent["state"] == "cancelled" and intent.get("no_run_evidence") is None:
            intent["no_run_evidence"] = {
                "kind": "authoritative_no_run",
                "observed_at": self.clock(),
            }
        return "cancelled"

    def acquire_lease(
        self, plan_id: str, worker_id: str, ttl_seconds: float
    ) -> int:
        if not isinstance(worker_id, str) or not worker_id.strip() or ttl_seconds <= 0:
            raise ValueError("Потрібні worker_id та додатний строк оренди")

        def mutate(state: dict[str, Any]) -> int:
            now = self.clock()
            if plan_id not in _active_reservation_refs(state["reservations_v7"]):
                raise ReservationConflict(f"Невідоме резервування: {plan_id}")
            if plan_id in state["results"]:
                raise ReservationConflict("Для завершеного результату повторна оренда заборонена")
            intent_id = state["intent_by_reservation"].get(plan_id)
            if (
                intent_id is not None
                and (
                    state["dispatch_intents"][intent_id]["state"] == "in_flight"
                    or state["dispatch_intents"][intent_id]["state"] == "blocked"
                    or state["dispatch_intents"][intent_id].get("conflict_evidence")
                )
            ):
                raise ReservationConflict("Заблокований dispatch не допускає нової оренди")
            previous = state["leases"].get(plan_id)
            if previous is not None and previous["expires_at"] > now:
                raise LeaseHeld(f"Оренда плану {plan_id} ще чинна")
            fence = 1 if previous is None else previous["fence"] + 1
            state["leases"][plan_id] = {
                "worker_id": worker_id,
                "fence": fence,
                "expires_at": now + ttl_seconds,
            }
            return fence

        return self._change(mutate)

    def heartbeat(
        self, plan_id: str, worker_id: str, fence: int, ttl_seconds: float
    ) -> float:
        if ttl_seconds <= 0:
            raise ValueError("Строк оренди має бути додатним")

        def mutate(state: dict[str, Any]) -> float:
            now = self.clock()
            lease = state["leases"].get(plan_id)
            if (
                lease is None
                or lease["worker_id"] != worker_id
                or lease["fence"] != fence
                or lease["expires_at"] <= now
            ):
                raise StaleLease("Heartbeat відхилено: оренда прострочена або застаріла")
            lease["expires_at"] = now + ttl_seconds
            return lease["expires_at"]

        return self._change(
            mutate,
            precondition=self._lease_precondition(plan_id, worker_id, fence),
        )

    def accept_result(
        self,
        plan_id: str,
        worker_id: str,
        fence: int,
        result_ref: str,
        *,
        author: str,
        reviewer: str,
        author_identity: str,
        reviewer_identity: str,
        intent_id: str,
        content_sha256: str,
        review_evidence_ref: str,
        review_evidence_sha256: str,
        artifact_bytes: bytes,
        review_evidence_bytes: bytes,
    ) -> str:
        if not all(
            isinstance(value, str) and value.strip()
            for value in (result_ref, author, reviewer, intent_id, review_evidence_ref)
        ):
            raise ValueError("Потрібні результат, ідентифікатори автора/рецензента та докази")
        if not isinstance(author_identity, str) or not author_identity.strip():
            raise ValueError("Потрібна валідна ідентичність автора")
        if not isinstance(reviewer_identity, str) or not reviewer_identity.strip():
            raise ValueError("Потрібна валідна ідентичність рецензента")
        if author_identity == reviewer_identity:
            raise ReviewRejected("Автор не може бути незалежним рецензентом")
        if not _valid_sha256(content_sha256) or not _valid_sha256(
            review_evidence_sha256
        ):
            raise ValueError("Потрібні SHA-256 результату та доказу рецензування")
        if not isinstance(artifact_bytes, bytes) or not isinstance(
            review_evidence_bytes, bytes
        ):
            raise ValueError("Потрібні байти артефакту та доказу рецензування")
        if hashlib.sha256(artifact_bytes).hexdigest() != content_sha256.lower():
            raise ReviewRejected("Байти артефакту не відповідають SHA-256")
        if (
            hashlib.sha256(review_evidence_bytes).hexdigest()
            != review_evidence_sha256.lower()
        ):
            raise ReviewRejected("Байти рецензії не відповідають SHA-256")
        if self.review_verifier is None:
            raise ReviewRejected("Локальний довірений verifier рецензії не налаштовано")
        review_claim = {
            "result_ref": result_ref,
            "author_identity": author_identity,
            "reviewer": reviewer,
            "reviewer_identity": reviewer_identity,
            "intent_id": intent_id,
            "artifact_bytes": artifact_bytes,
            "content_sha256": content_sha256.lower(),
            "review_evidence_ref": review_evidence_ref,
            "review_evidence_bytes": review_evidence_bytes,
            "review_evidence_sha256": review_evidence_sha256.lower(),
        }
        try:
            verified = self.review_verifier(review_claim)
        except Exception as exc:
            raise ReviewRejected("Перевірка рецензії завершилася помилкою") from exc
        if verified is not True:
            raise ReviewRejected(
                "Verifier не підтвердив особу, байти, прив'язку та схвалення рецензії"
            )

        def mutate(state: dict[str, Any]) -> str:
            now = self.clock()
            if plan_id not in _active_reservation_refs(state["reservations_v7"]):
                raise ReservationConflict(f"Невідоме активне резервування: {plan_id}")
            lease = state["leases"].get(plan_id)
            if (
                lease is None
                or lease["worker_id"] != worker_id
                or lease["fence"] != fence
                or lease["expires_at"] <= now
            ):
                raise StaleLease("Результат відхилено через застарілий fence")
            intent = state["dispatch_intents"].get(intent_id)
            if (
                intent is None
                or intent.get("plan_id") != plan_id
                or intent.get("state") != "dispatched"
                or intent.get("run_ref") != result_ref
            ):
                raise ReservationConflict(
                    "Артефакт не прив'язано до підтвердженого наміру цього плану"
                )
            existing = state["results"].get(plan_id)
            proposed = {
                "result_ref": result_ref,
                "author": author,
                "reviewer": reviewer,
                "fence": fence,
                "worker_id": worker_id,
                "author_identity": author_identity,
                "reviewer_identity": reviewer_identity,
                "content_sha256": content_sha256.lower(),
                "review_evidence_ref": review_evidence_ref,
                "review_evidence_sha256": review_evidence_sha256.lower(),
                "intent_id": intent_id,
            }
            if existing is not None:
                if existing == proposed:
                    return "duplicate"
                raise ReservationConflict("Для резервування вже є інший результат")
            state["results"][plan_id] = proposed
            return "accepted"

        return self._change(
            mutate,
            precondition=self._lease_precondition(plan_id, worker_id, fence),
        )

    def recover_confirmed_dispatch(
        self, plan_id: str, intent_id: str, *, run_ref: str, proof_ref: str
    ) -> str:
        """Promote an observed receipt only after the original dispatch attempt has exited.

        The verifier must independently bind the exact plan, immutable intent, and
        receipt to a trusted, terminal record of the originating dispatcher.
        A timeout, unfenced liveness check, or caller assertion is not proof.
        """
        if not all(
            isinstance(value, str) and value.strip()
            for value in (plan_id, intent_id, run_ref, proof_ref)
        ):
            raise ValueError("Потрібні план, намір, квитанція та посилання на доказ")
        if self.dispatch_exit_verifier is None:
            raise ReviewRejected("Не налаштовано перевірку завершення диспетчера")
        claim = {
            "plan_id": plan_id, "intent_id": intent_id, "run_ref": run_ref,
            "proof_ref": proof_ref,
        }
        try:
            verified = self.dispatch_exit_verifier(claim)
        except Exception as exc:
            raise ReviewRejected("Помилка перевірки доказу завершення диспетчера") from exc
        if verified is not True:
            raise ReviewRejected("Не доведено квитанцію та завершення цього диспетчера")

        def mutate(state: dict[str, Any]) -> str:
            intent = state["dispatch_intents"].get(intent_id)
            if (
                intent is None
                or intent.get("plan_id") != plan_id
                or state["intent_by_reservation"].get(plan_id) != intent_id
            ):
                raise ReservationConflict("Квитанція не прив'язана до наміру плану")
            if not intent.get("conflict_evidence") and intent["state"] == "dispatched":
                if intent.get("run_ref") == run_ref:
                    return "dispatched"
            if intent["state"] != "in_flight" or intent.get("conflict_evidence"):
                raise DispatchNeedsReconciliation("Намір не придатний до відновлення")
            if plan_id not in _active_reservation_refs(state["reservations_v7"]):
                raise ReservationConflict("План уже не активний")
            if intent.get("observed_run_ref") != run_ref or intent.get("run_ref") not in {None, run_ref}:
                raise DispatchNeedsReconciliation("Квитанція не збігається зі звіреним запуском")
            intent.pop("observed_run_ref")
            intent["run_ref"] = run_ref
            intent["dispatch_exit_proof_ref"] = proof_ref
            intent["state"] = "dispatched"
            return "dispatched"

        return self._change(mutate)

    def recover_abandoned_intent(
        self,
        intent_id: str,
        *,
        authoritative_no_run: bool,
        no_live_dispatch: bool,
        proof_ref: str,
    ) -> str:
        """Безпечно термінує занедбаний dispatch лише за перевіреним доказом."""
        return self.cancel_intent(
            intent_id,
            authoritative_no_run=authoritative_no_run,
            no_live_dispatch=no_live_dispatch,
            proof_ref=proof_ref,
            _allow_in_flight=True,
        )

    def finish_no_run(
        self,
        plan_id: str,
        *,
        intent_id: str | None = None,
        authoritative_no_run: bool = False,
        no_live_dispatch: bool = False,
        proof_ref: str | None = None,
    ) -> str:
        if (
            not isinstance(intent_id, str)
            or not intent_id.strip()
            or not isinstance(proof_ref, str)
            or not proof_ref.strip()
        ):
            raise ReviewRejected("Звільнення без запуску потребує наміру та proof_ref")

        self._verify_cancellation(
            intent_id,
            authoritative_no_run=authoritative_no_run,
            no_live_dispatch=no_live_dispatch,
            proof_ref=proof_ref,
        )

        def mutate(state: dict[str, Any]) -> str:
            reservations = state["reservations_v7"]
            intent = state["dispatch_intents"].get(intent_id)
            if (
                intent is None
                or intent["plan_id"] != plan_id
                or state["intent_by_reservation"].get(plan_id) != intent_id
            ):
                raise DispatchNeedsReconciliation(
                    "Доказ скасування не належить наміру цього плану"
                )
            for archived in reservations["history"]:
                if archived.get("id") == plan_id:
                    if (
                        archived.get("release_reason") == "verified_no_run"
                        and intent["state"] == "cancelled"
                        and intent.get("cancellation_proof_ref") == proof_ref
                        and not intent.get("conflict_evidence")
                    ):
                        return "duplicate"
                    raise DispatchNeedsReconciliation(
                        "Архівний план не дозволяє нове або конфліктне скасування"
                    )
            active = _active_reservation_refs(reservations)
            owner = active.get(plan_id)
            if owner is None:
                raise ReservationConflict(f"Невідоме активне резервування: {plan_id}")
            if plan_id in state["results"]:
                raise ReservationConflict(
                    "Прийнятий результат забороняє звільнення як беззапускове"
                )
            for other_intent in state["dispatch_intents"].values():
                if other_intent["plan_id"] == plan_id and (
                    other_intent["state"] == "blocked"
                    or other_intent.get("conflict_evidence")
                ):
                    raise DispatchNeedsReconciliation(
                        "Конфлікт dispatch блокує звільнення резервування"
                    )
            lease = state["leases"].get(plan_id)
            if lease is not None and lease["expires_at"] > self.clock():
                raise LeaseHeld(
                    "Чинну оренду не можна звільнити до її завершення"
                )
            # Скасування й архівація публікуються одним CAS. Кожен
            # повтор після конкурентного запису знову перевіряє всі умови.
            self._apply_verified_cancellation(state, intent_id, proof_ref)
            if (
                intent.get("no_run_evidence", {}).get("kind") != "authoritative_no_run"
                or intent.get("run_ref") is not None
            ):
                raise DispatchNeedsReconciliation(
                    "Звільнення потребує підтвердженої відсутності запуску"
                )
            plan = reservations["plans"][owner]
            plan["status"] = "СКАСОВАНО / ВІЛЬНА"
            plan["finished_at"] = self.clock()
            plan["release_reason"] = "verified_no_run"
            reservations["history"].append(plan)
            reservations["plans"][owner] = None
            state["leases"].pop(plan_id, None)
            return "finished_no_run"

        return self._change(mutate)

    def release_no_run(
        self,
        plan_id: str,
        *,
        intent_id: str | None = None,
        authoritative_no_run: bool = False,
        no_live_dispatch: bool = False,
        proof_ref: str | None = None,
    ) -> str:
        return self.finish_no_run(
            plan_id,
            intent_id=intent_id,
            authoritative_no_run=authoritative_no_run,
            no_live_dispatch=no_live_dispatch,
            proof_ref=proof_ref,
        )

    def finish(
        self,
        plan_id: str,
        *,
        no_run: bool = False,
        intent_id: str | None = None,
        authoritative_no_run: bool = False,
        no_live_dispatch: bool = False,
        proof_ref: str | None = None,
    ) -> str:
        if no_run or intent_id is not None or proof_ref is not None:
            return self.finish_no_run(
                plan_id,
                intent_id=intent_id,
                authoritative_no_run=authoritative_no_run,
                no_live_dispatch=no_live_dispatch,
                proof_ref=proof_ref,
            )
        def mutate(state: dict[str, Any]) -> str:
            reservations = state["reservations_v7"]
            for archived in reservations["history"]:
                if archived.get("id") == plan_id:
                    return "duplicate"
            active = _active_reservation_refs(reservations)
            owner = active.get(plan_id)
            if owner is None:
                raise ReservationConflict(f"Невідоме активне резервування: {plan_id}")
            if plan_id not in state["results"]:
                raise ReservationConflict("Завершення потребує прийнятого результату")
            for intent in state["dispatch_intents"].values():
                if intent["plan_id"] == plan_id and (
                    intent["state"] == "blocked"
                    or intent.get("conflict_evidence")
                ):
                    raise DispatchNeedsReconciliation(
                        "Конфлікт dispatch блокує звільнення резервування"
                    )
            lease = state["leases"].get(plan_id)
            if lease is not None and lease["expires_at"] > self.clock():
                raise LeaseHeld("Чинну оренду не можна звільнити до її завершення")
            plan = reservations["plans"][owner]
            plan["status"] = "ЗАВЕРШЕНО / ВІЛЬНА"
            plan["finished_at"] = self.clock()
            reservations["history"].append(plan)
            reservations["plans"][owner] = None
            state["leases"].pop(plan_id, None)
            return "finished"

        return self._change(mutate)

    def checkpoint(self, plan_id: str, checkpoint_id: str, project: str) -> None:
        def mutate(state: dict[str, Any]) -> None:
            refs = _reservation_refs(state["reservations_v7"])
            if plan_id not in refs:
                raise ReservationConflict(f"Невідоме резервування: {plan_id}")
            checkpoint = {
                "reservation_ref": {"owner": refs[plan_id], "plan_id": plan_id}
            }
            existing = state["checkpoints"].get(checkpoint_id)
            if existing is not None and existing != checkpoint:
                raise ReservationConflict(
                    f"Ідентифікатор checkpoint зайнятий: {checkpoint_id}"
                )
            state["checkpoints"][checkpoint_id] = checkpoint
            ids = state["project_index"].setdefault(project, [])
            if checkpoint_id not in ids:
                ids.append(checkpoint_id)

        self._change(mutate)

    def recover(self) -> dict[str, list[str]]:
        """Перевіряє локальний стан, не запускає виконавців і не вгадує результат."""
        state = self.store.load().value
        validate_state(state)
        now = self.clock()
        unresolved = [
            intent_id
            for intent_id, intent in state["dispatch_intents"].items()
            if intent["state"] in {"prepared", "in_flight", "ambiguous"}
        ]
        blocked = [
            intent_id
            for intent_id, intent in state["dispatch_intents"].items()
            if intent["state"] == "blocked" or intent.get("conflict_evidence")
        ]
        expired = [
            plan_id
            for plan_id, lease in state["leases"].items()
            if lease["expires_at"] <= now
        ]
        return {
            "unresolved_intents": unresolved,
            "uncertain_intents": unresolved,
            "blocked_intents": blocked,
            "expired_leases": expired,
        }
