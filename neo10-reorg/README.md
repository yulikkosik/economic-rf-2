# Neo10 reorganization — source-only candidate

**Status: HOLD_DEPLOYMENT.** This directory is not the running Neon handler and
does not replace NeoIn. It implements and tests local reference behavior, with
external capabilities deliberately represented by authenticated adapter
contracts. It must not be installed as the shared `dot2coordwake` entrypoint.

## Canonical rules and protection

The owner's exact 15 rules and goal live in the existing [canonical Space
registry](https://chatgpt.com/space/page_407b8394287481919d00885a696eaad3).
`rules.txt` is a byte-exact deployable **replica**, not a competing registry.
Version `NEO10-RULES-20261224-2341-R01`, SHA-256
`810667eec9404d2a4383658fa8b12c41677c90c37d186e21e7ba09d2dd4f1cef`.
Encoding UTF-8, LF, exactly one terminal LF. The canonical Page was independently
read back and matched. A trusted deployment pin must be independently verified,
not merely taken from an editable manifest; local checks do not prevent an
administrator from modifying both code and pins. A mismatched rule pin blocks
external effects without disabling read-only health observations.

## Components

- `engine.py`: Python durable reference orchestration state machine; independent
  ten-minute health slots, pending and unknown effect reconciliation, typed
  diagnosis and plan decisions, independently verified results, authorization and
  quota-aware delegation, restart only after accepted technical evidence.
- `neon-diagnosis.mjs`: Node.js source-only read-only diagnosis adapter, based on
  the observed existing receipt/ACK schemas. An authenticated evidence adapter
  and actual deployed entrypoint integration are required.
- `test_engine.py`, `qa_engine_test.py`, `qa_registry_test.py`,
  `test-neon-diagnosis.mjs`, `qa_neon_diagnosis.test.mjs`: developer and independent fixtures; not live tests.
- `qa-acceptance.md`: rule-by-rule and fault-by-fault acceptance matrix.
- `preflight.py`: checks fixed rules hash and actually runs local tests. Exit 2
  means local pass but **deployment remains on HOLD**; exit 1 means local fail.
  It never performs a deployment, never sends agent commands and is not a
  replacement for authenticated independent review.

## Why no live replacement yet

The active Neon function is shared by the monitoring route /check and the NeoIn
route /wake. Deployment 169 metadata and configuration are archived privately;
the exact full source and rollback bundle from deployment 169 have not been
retrieved. An earlier exact historical R02 source does not establish parity
with deployment 169. Do not replace the shared entrypoint based on this
prototype or assume missing ACK proves that NeoIn has stopped.

There is no proof that the legacy application config NEO10_GATE,
NEO10_INCIDENT_GATE and NEO10_INCIDENT_PROVIDER_POLICY are platform-wide
requirements. They also cannot be removed blindly. The old gate was scoped to
a one-shot maintenance send. The new system must decouple read-only diagnosis
from all pending external effects, while preserving platform authorization,
verified included quota, idempotency and durable unknown-outcome reconciliation.

## Required production integration and acceptance

1. Obtain deployment 169 and exact NeoIn sender/receiver sources from their
   existing owner-controlled source or verified backup, hash the bytes and
   validate a rollback procedure outside production.
2. Preserve /wake and unrelated triggers; port the engine to the actual Node.js
   runtime or provide a reviewed supported existing host adapter. SQLite here
   is a local test store, not proof of shared Neon persistence.
3. Integrate with the actual existing authoritative store using atomic
   transactions/CAS and authenticated source evidence. Confirm identities,
   included quotas, supported commands, delivery receipts, no effect before
   authorization, and provider-side fencing. Never replay uncertain effects.
4. Check the rule version and hash at each cycle and each proposed deployment.
   Establish independent code review bound to the release digest and exact
   rollback bytes.
5. Exercise all 15 user rules and all 15 failure cases on an isolated route;
   obtain actual evidence for external model, task, repair and restart
   operations. Local fixture passes are insufficient.
6. Only after independent acceptance, deploy on the existing approved route.
   Read back actual deployment and verify all six consecutive 10-minute
   end-to-end cycle receipts and a 24-hour observation window (144 planned
   slots), explicitly distinguishing unavailable observations, unresolved
   incidents, and successful recoveries. Never count deployment 169's old
   function logs as new-version tests.
