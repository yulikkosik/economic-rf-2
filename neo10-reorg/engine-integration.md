# Neo10 reorganization candidate — integration contract

**Source-only candidate / HOLD for live deployment.** This implements a local
reference state machine, not the currently running deployment 169. It makes no
network requests itself. The fixture test adapters are not real provider or
Neon connections. Do not deploy this by substituting it for `dot2coordwake`:
the active shared `/wake` handler, deployment ZIP, provider contracts,
canonical state and rollback must first be authenticated and preserved.

## Rules and scheduling

- Supply the owner-approved version and SHA-256 as *trusted* deployment pins.
  `Registry.check` matches the exact UTF-8 bytes and extracts the quoted prompt
  from owner rule 4; it never uses generated instructions as rule authority.
- `Engine` additionally pins the version, SHA and control phase to a durable store.
  Default phase is 300 epoch seconds (cron minute :05, :15, :25, :35, :45, :55).
- Existing authenticated Neon trigger must feed **tick** separately from the
  bounded worker **advance**. Do not add a second trigger or call a public
  unverified URL. Bind provider invocation/slot to a trusted clock. Supply
  actual now, not the convenience fixture default. A rules mismatch logs HOLD
  and permits an isolated non-effecting factual probe; no agent work/effects.
- Absent ACK, quota, agent availability or repair state cannot disable the
  independent probe once each slot. Health probe adapter must have a real
  bounded timeout; an independently scheduled next slot must be possible even
  when a worker stalls.

## Adapter obligations (not yet connected)

Implement the `Adapter` protocol with authenticated provider evidence and
strict, operation-specific grants. Neither `verify()` nor `authorize()` may
merely trust a payload flag. Provider tokens remain private; sanitize logs
and configuration before handing them to the engine.

| Callback | Contract |
|---|---|
| observe(slot,now) | independent actual NeoIn status + provider ref and valid epoch observation time; no commands/writes |
| verify(kind,evidence) | authenticate provenance, scope, principal, target operation, time and technical evidence; fail closed |
| capacity(agent,kind,now) | current verified reachability and included quota; false/unknown blocks only that agent; never spend paid quota |
| authorize(op) | validate the exact typed action and scope under actual permissions; forbid arbitrary execution of AI output |
| perform(op) | bounded call, immutable op id, provider-side idempotency and receipts; independently enforce permission/quota |
| lookup(op) | read-only reconciliation/receipt probe; no implicit replay |
| safe_procedures(diagnostics) | configured finite safe self-procedure allowlist, independently authenticated; not arbitrary LLM commands |

A `SENDING` operation may have had an effect even if no ACK returns. Preserve
`UNKNOWN`/pending state, reconcile, and never resend it blindly. For effectful
`NO_EFFECT`, authenticated provider evidence must prove **no effect, no active
execution, and a durable fence against any late/in-flight sends** of the same
operation ID. A local timeout, missing row or incorrect status flag is not proof.
Implement provider-side operation fences before allowing production reassignment.

Plan/task data is typed. A recommended scope is not authority; each effect
requires the adapter grant. A distinct independent technical verifier must
bind its evidence to the exact dispatched op ID; dispatch receipt/ACK alone
is not successful repair. Recovery needs an actual restart receipt plus
independent verification and a later factual healthy control probe.

## Persistence and release

SQLite is a local, persisted reference implementation and not the live
Postgres/Space schema; a durable server integration needs authentic transaction
semantics and a shared append-only receipt exporter (redacted events with
idempotent cursor and verified delivery). Do not use ephemeral serverless
filesystem state. Reconcile existing pending/unknown claims first; preserve
existing logs; migrate through the owner's admission process, not an unapproved
write to main, canonical data or unrelated handlers.

Local verification (Python 3.12, stdlib only):

```sh
python3 -m unittest -v test_engine.py qa_engine_test.py
```

This validates fixture behavior only, not the provider adapter, platform quota,
AD/ACK route, simultaneous real cycles, actual self-repair or restart. A
production rollout needs the exact old deployment ZIP/source and rollback
evidence, real provider authorization and verified capacity, authenticated
trigger/receipt and shared-memory adapters, real integration tests for all
15 rules, independent admission, and then six consecutive actual control
cycles and actual 24-hour stability observation. No live deployment has
occurred. A denied or unproven route remains HOLD (no bypass).
