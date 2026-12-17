# Запуск ядра Дота — 18.12.2026, 00:49 за Києвом

Кандидат: `8badeb196caa6bf9fbddaf150e6bfc01211914c7`. Свіжа копія базового ZIP і закріпленої фікстури, хеші перевірені. **49/49 регресійних тестів**.

Після втраченої відповіді із зафіксованим станом `ambiguous` новий процес не повторив виклик, звірив результат 1111111100, відхилив саморецензування, прийняв умовно перевірений артефакт і звільнив слот. Рецензент і виконавець імітовані, не Gemini/Енжі.

При примусовому завершенні процесу між записом результату та квитанцією намір лишається `in_flight`. Доказ знайдено і зафіксовано, повтор заблоковано, але API ядра не переводить цей стан у завершений без підтвердження, що початковий диспетчер уже не працює. **Автоматичне відновлення цього сценарію не пройдено; не виробничий запуск.** Не прибирати запобіжник для живого диспетчера. Потрібен окремий перевірений доказ завершення початкового диспетчера з прив’язкою до того самого наміру та квитанції.

## Журнал
```text
2026-12-17T22:49:58Z
Python 3.12.16
829ee8f854e771edeefade8b3d9fb4c67d1e39dad6f6f43e9aa7b120ff6f0279  base.zip
800893928887cf7da3c5cebc20ac5a60c3ffb981d5b64780c7b4e6b67ebbd3ee  core-compare.patch
093ca0271eb434a58340dc039ada75e3640cafb9
test_urllib_transport_uses_bounded_timeout (test_github_store.GitHubStoreTests.test_urllib_transport_uses_bounded_timeout) ... ok

----------------------------------------------------------------------
Ran 49 tests in 0.719s

OK
=== timeout ===
Reserved one isolated slot
Local worker produced one result; simulating process exit before receipt
Fresh process recovered the intent and blocked a duplicate launch
Author self-review rejected
Accepted simulated result 1111111100; archived once and released slot
SMOKE PASS
=== hard ===
Reserved one isolated slot
Local worker produced one result; simulating process exit before receipt
Fresh process recovered the intent and blocked a duplicate launch
HARD EXIT LIMITATION: positive evidence recorded, but dispatch remains in_flight; no duplicate, no lease, no automatic completion
Pinned fixture unchanged. Local simulation only.
```

## Повторення
У тестовому дереві після накладання патча збережіть наведений код як `smoke.py`. Для кожного режиму використовуйте новий каталог стану: `PYTHONPATH=coordinator-pilot python3 smoke.py dispatch timeout` (код виходу 43), потім `PYTHONPATH=coordinator-pilot python3 smoke.py recover timeout`; окремо `dispatch hard` (42) та `recover hard`. SHA-256 сценарію: `c0199876b9b7473b0aa5b1a17b2e9c91ae26d4a9bf9f577ef08f66db0e83b642`.

```python
import hashlib, json, os, sys
from pathlib import Path
from core import (Coordinator, LocalFileBackend, DispatchNeedsReconciliation,
                  DispatchAmbiguous, ReservationConflict, ReviewRejected, validate_state)
mode = sys.argv[2]
root = Path("smoke-state-" + mode)
root.mkdir(exist_ok=True)
fixture = Path("docs/chat-history/reservations-v7.json")
state = root / "state.json"
plan, ref, worker = "DOT-CORE-SMOKE-01", "artifact://local/dot-core-smoke-01", "sim-worker"
digest = lambda value: hashlib.sha256(value).hexdigest()
if sys.argv[1] == "dispatch":
    c = Coordinator(LocalFileBackend.from_fixture(fixture, state), clock=lambda:1000)
    c.reserve("gemini", plan, "coordinator-pilot/dot-core-smoke-01",
              ["Перевірити контрольне обчислення"], source="manual", started_at="2026-12-17")
    print("Reserved one isolated slot", flush=True)
    def effect(intent):
        with (root / "result.json").open("x") as f:
            json.dump({"intent": intent, "sum": 123456779+987654321}, f)
            f.flush()
            os.fsync(f.fileno())
        print("Local worker produced one result; simulating process exit before receipt", flush=True)
        if mode == "hard":
            os._exit(42)
        raise TimeoutError("lost response")
    try:
        c.dispatch_once(plan, effect)
    except DispatchAmbiguous:
        assert mode == "timeout"
        sys.exit(43)
    raise AssertionError("unexpected dispatch return")
backend = LocalFileBackend(state)
evidence = b"local review: verified known arithmetic and intent binding"
data = (root / "result.json").read_bytes()
body = json.loads(data)
intent = body["intent"]
assert body["sum"] == 1111111100
def verify(claim):
    return claim["reviewer_identity"] == "local-sim-reviewer" and claim["intent_id"] == intent and claim["artifact_bytes"] == data and claim["review_evidence_bytes"] == evidence
c = Coordinator(backend, clock=lambda:1001, review_verifier=verify)
assert c.recover()["unresolved_intents"] == [intent]
def disallowed(_):
    raise SystemExit("duplicate worker was called")
try:
    c.dispatch_once(plan, disallowed)
except DispatchNeedsReconciliation:
    print("Fresh process recovered the intent and blocked a duplicate launch")
else:
    raise AssertionError("duplicate accepted")
observed = c.reconcile(intent, "found", run_ref=ref)
if mode == "hard":
    assert observed == "in_flight"
    try:
        c.acquire_lease(plan, worker, 5)
    except ReservationConflict:
        print("HARD EXIT LIMITATION: positive evidence recorded, but dispatch remains in_flight; no duplicate, no lease, no automatic completion")
    else:
        raise AssertionError("lease granted for unresolved dispatch")
    assert backend.load().value["reservations_v7"]["plans"]["gemini"]["id"] == plan
    sys.exit(0)
assert observed == "dispatched"
lease = c.acquire_lease(plan, worker, 5)
kwargs = dict(author="sim-author", reviewer="sim-reviewer", author_identity="sim-author",
              intent_id=intent, content_sha256=digest(data), review_evidence_ref="review://local",
              review_evidence_sha256=digest(evidence), artifact_bytes=data, review_evidence_bytes=evidence)
try:
    c.accept_result(plan, worker, lease, ref, reviewer_identity="sim-author", **kwargs)
except ReviewRejected:
    print("Author self-review rejected")
else:
    raise AssertionError("self-review accepted")
assert c.accept_result(plan, worker, lease, ref, reviewer_identity="local-sim-reviewer", **kwargs) == "accepted"
c = Coordinator(LocalFileBackend(state), clock=lambda:1007)
assert c.finish(plan) == "finished"
assert c.finish(plan) == "duplicate"
final = backend.load().value
assert final["reservations_v7"]["plans"]["gemini"] is None
assert sum(x["id"] == plan for x in final["reservations_v7"]["history"]) == 1
assert final["results"][plan]["content_sha256"] == digest(data)
validate_state(final)
print(f"Accepted simulated result {body['sum']}; archived once and released slot")
print("SMOKE PASS")
```
