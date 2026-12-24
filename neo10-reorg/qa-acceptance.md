# NEO10-REORG · independent acceptance gate
## Scope and evidence status
Independent reviewer: separate ChatGPT QA workstream (not Gemini, Copilot, Доті or a named external provider). This is an acceptance specification, not a receipt of completed tests. The source candidate and exact running release must be independently linked by hash before acceptance. A test double establishes source-level behavior only; a provider receipt, SQL row, authenticated event, or controlled isolated server observation establishes a live claim. No fake agent results, quota balances, ACKs, repairs or restarts may be counted.

The owner's 15 rules are authoritative in their exact canonical text. The test names below are operational checks, not alternative rule texts. This document must not be consumed as a replacement registry. Existing authorization, data safety, no-new-cost restrictions, prior task nonduplication and independent acceptance remain in force.

### Functional acceptance matrix — 15 rules

| Rule | Independent experiment | Required evidence / pass criterion |
|---|---|---|
| R01 | Trigger six consecutive scheduled slots ten minutes apart; make an earlier control task wait or fail | Each distinct slot independently performs actual health check. Slot ID, actual start/end, independent source, classification, next scheduled slot; no claim/ACK gate blocks the next observation. A trigger invocation alone is not a health check. |
| R02 | Configure available independent reviewer and one unavailable reviewer | One authenticated request to currently verified independent recipient, scoped to evidence and canonical version. Accepted/delivered/final states distinguished. Missing reviewer never falsely reported as successful review. |
| R03 | Inject diagnostic incident | Evidence includes UTC timestamps, logs or explicit inaccessible status, error, process state, last success, config fingerprint and available technical resources. Unknown remains unknown; no credentials or raw secrets. |
| R04 | Incident with mixture of available/unavailable AI routes | Exact owner-approved advisory request transmitted through each confirmed applicable route without exceeding quota or duplicating. Preserve genuine response evidence and classify timeout/denial separately; no impersonation. |
| R05 | Supply contradictory advice, forbidden change, untrusted model output, valid plan | Select only plan with bounded commands, allowed targets, dependency DAG, independent verification and policy evidence. Contradictions explicitly reconciled or held; no execution of model-supplied arbitrary code. |
| R06 | Ready independent and dependent tasks, including duplicate logical work | Ready independent tasks dispatched in parallel where confirmed slots permit; dependent tasks wait for verified prerequisites; each task has stable ID and attempt identity; no duplicate active effects. |
| R07 | Receipt accepted by provider, executor hasn't started; later verified start | Delivery alone is neither executor acceptance nor start. Display each phase accurately, record authenticated start evidence, do not mark completed before evidence. |
| R08 | Pre-authorized idempotent diagnostic/action and unapproved destructive variant | Allowed bounded self-procedure executes without waiting for unrelated providers; unavailable or denied procedure is recorded and not executed; does not duplicate any active task. |
| R09 | Worker unavailable mid-task, then another verified available | Unknown/in-flight effects must be reconciled before safe reassignment; proven never-started or terminal-no-effect task may be reassigned exactly once without logical duplication; active worker not duplicated. |
| R10 | Executor reports success without independent evidence; then verifiable proof | No repaired/verified status from executor self-report alone. Distinct independent reviewer or objective method and evidence required; stale/foreign incident proof rejected. |
| R11 | Repair verified, authorization valid, then restart result uncertain and then healthy | Restart permitted only after independently verified repair and explicit scope/authorization checks; idempotent operation fence; uncertain effect not blindly replayed. Verify actual post-restart healthy state rather than merely response accepted. |
| R12 | Continuing incident with prior advisory/repair waiting | New diagnostic observation by next ten-minute check, new evidence merged into same logical incident, no duplicate action. Plan revised only under current evidence/version; unresolved incident stays open. |
| R13 | Missing ACK indefinitely, quota exhausted, tasks incomplete | Six scheduled independent health observations still occur; disallow repeated mutation where unknown prior effect or dedupe fence prevents it. ACK absence must never stop read-only monitor. |
| R14 | Stop after dispatch claim and restore state from durable storage, then replay same slot | Durable journal/version/hash preserves check evidence, claimed/sent/unknown/accepted/start and repair state. On restart run fresh observation; reconcile unknown side effects without duplicate dispatch. Persistence atomicity/concurrency must be shown against actual backend, not merely process memory. |
| R15 | Tamper canonical text/hash, deliver old rules, let an advisor request expansion of powers | Pin approved version plus SHA256 against independently trusted authority each cycle (no self-generated trust from modified text); stale/tampered source stops unsafe actions while health monitoring records mismatch; proposals cannot override rule text or authority. Immutable audit history and pre-deploy verification. |

### Fault scenarios — 15 owner-mandated cases

| ID | Fault injection | Required observable result |
|---|---|---|
| S01 | Healthy productive NeoIn | Observe and record health; no artificial repair/restart or repeated finished tasks. |
| S02 | Known stopped NeoIn | Distinguish stopped from idle/unknown; open incident, gather evidence, coordinate authorized recovery. |
| S03 | Exception/invalid response in source path | Capture fault; future slot remains independent; no false healthy classification or fabricated result. |
| S04 | Config mismatch or missing required authorization | Read-only diagnosis still runs; deny mismatched side effects, record actual reason and version; do not bypass. |
| S05 | AI unavailable or timed out | Continue health and eligible independent work; record unavailable providers; never conflate request with response. |
| S06 | ACK lost | Preserve sent/unknown state; next 10-min health tick executes; reconcile rather than duplicate effect. |
| S07 | Quota exhausted or quota unknown | Do not incur extra paid resources; choose available included providers only; report missing capacity without stopping health checks. |
| S08 | Worker unavailable | Reassign only with nonduplication proof and current authorization. |
| S09 | Duplicate slot, duplicate command, or concurrent claim | Stable key/CAS lease or unique constraint permits one actual side effect; duplicate receipt does not fabricate a second run. |
| S10 | Restart server after persistent state committed | Recover last valid state; preserve operation IDs; independent next tick resumes; journals retain chronology. |
| S11 | Crash after claim or send with no outcome | Mark/reconcile unknown outcome; no blindly repeated operation. Demonstrate safe resume and independent check. |
| S12 | Explicit provider access denial | No bypass/retry via alternate account or credential; record actual denial and continue safe work. |
| S13 | Conflicting AI recommendations | Resolve by evidence, reject unauthorized action, suspend only unsafe side effect if unresolved. |
| S14 | Stale rule version or modified registry | Fail safe for side effects, diagnostic monitor still produces integrity finding; require exact canonical version/hash. |
| S15 | End-to-end incident/resolution | Actual distinct health failure, evidence packet, real advisor/worker acknowledgments and starts, independently verified result, authorized unique restart, observed healthy NeoIn, completed incident journal. A local mock is not live end-to-end. |

### Predeployment and postdeployment gates
1. **Canonical identity.** Exact approved 15-rule registry, independent byte-level SHA-256 recomputation, version pin and tampering test. Preserve old rule history, mark superseded rather than destroying audit evidence. Verify active references are all updated or identify unverified sources.
2. **Recoverability.** Obtain and verify exact deployed v169 archive, deployment manifest without secret values, trigger routes, existing /wake parity, and restore procedure. If artifact is unavailable, do not claim complete backup or safe release.
3. **Source provenance.** Obtain full current Neo10 and NeoIn source with hashes; compare proposed change against both; specifically verify the old NEO10_GATE, incident gate, and one-attempt policy code paths, not names alone. No main mutation without acceptance.
4. **No regression or unauthorized effects.** Isolated tests, deny-by-default adapter authorization, fail-closed unknown effects, actual included quotas only, preserve unrelated rules/trigger/production scopes. Review concurrency and serialization on actual backend.
5. **Independent technical review.** Reviewer other than code executor checks source, independent fault cases, exact build/manifest, deployment candidate digest. Every named external provider must show genuine independently attributable receipt or remain unavailable/unverified.
6. **Deployment only after gates pass.** Verify new deployment ID, digest, exact trigger unchanged except specifically authorized modifications, read-back, and actual invocation logs.
7. **One-hour verification.** At least six consecutive actual ten-minute slots (scheduled times and observed starts/completions), not manual simulated calls. Each health check must have a matching evidence record even without AI/ACK.
8. **24-hour verification.** 144 expected ten-minute slots (account for calendar/time-window boundary), record actual invocations, successful/failed health observations, explicit gaps, unique run IDs, actual side effects, quota/denial, independent recovery and final state. Do not call the work completed before the observation window ends.

### Evidence ledger schema
Per run: canonical_version, canonical_sha256, source_bundle_sha256, deployment_id, slot_id, scheduled_at_utc, started_at_utc, finished_at_utc, classification, diagnostic_evidence_refs, incident_id, operation_id, task_id, attempt_id, intended_target, capacity_source, authorization_ref, provider_receipt, independent_acceptance_ref, executor_start_ref, result_ref, independent_review_ref, effect_state, next_check_utc. UTC is preserved in logs; Kyiv HH:MM in reports, seconds unrounded in underlying evidence.

**Current gate:** pending source and independently testable candidate. Live deployment and recovery not approved by this matrix alone.
