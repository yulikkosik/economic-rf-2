# Independent QA result — PASS_LOCAL_ONLY / HOLD_DEPLOYMENT

Reviewer: independent ChatGPT QA workstream, not Gemini or another named external service. No live model requests, DB writes, trigger mutations, deployment or actual repair/restart were performed by this reviewer.

## Verified canonical rule registry
- Version: NEO10-RULES-20261224-2341-R01.
- Canonical Space page sequence 34; block c7ea27ac-37de-4ddf-ace1-bb875c3cb746.
- Independent fresh read extracted exactly 6160 UTF-8/LF bytes from fenced canonical text. It matched local rules.txt byte-for-byte.
- Independently computed SHA-256: 810667eec9404d2a4383658fa8b12c41677c90c37d186e21e7ba09d2dd4f1cef.
- Active canonical Page negative search returned zero occurrences of previous rule version NEO10-RULES-20261224-1146, NEO10-R03, and the two previous rules' opening phrases. Scope: this Page only.

## Verified source fixtures
Engine reviewed: SHA-256 3377736c5fbee91f7ecb2ab49a9014ade7388d5041fa2deeeac9da4bca55b5fb.
Node diagnostic module reviewed: SHA-256 7bfcf5e6b4b13f57bb3d88aa282cbd5bb123766efc8cc0a89fe0c2ec0dbe1c1b.

| Suite | Command (from directory) | Actual result |
|---|---|---|
| Registry | python3 qa_registry_test.py | 3/3 passed |
| Orchestration reference | python3 qa_engine_test.py | 22/22 passed |
| Diagnostic adapter | node --test qa_neon_diagnosis.test.mjs | 6/6 passed |
| Independent fixture total | | 31/31 passed |

The intermediate QA run caught four functional deficiencies: rejected plans could not replan on fresh evidence; expired pre-send claimants could steal later claim generations; interrupted probes remained in PROBING; allowed self-repair waited for another worker invocation when all AI routes were unavailable. Implementation amended these and the final independent suite passed all four regressions. QA also identified a UTC phase mismatch: prior source expected :00/:10 slots while live timer uses :05/:15 etc. Final source pins 300 seconds and the independent tests use that phase.

The diagnostic adapter's static SQL is a scoped SELECT with existing receipt and ACK table names and fixed prefix filters. It performs separate read-only reader contracts concurrently, handles timeouts and access denials without suppressing unrelated evidence, and does not infer STOPPED from missing ACK. It proves /check attribution only for matching trusted route/trigger records, not schedule alignment. It cannot prove operational NeoIn health without authenticated direct process observation. Its injected live transport, role/ACL authorization, authenticated evidence verification, and provider cancellation behavior are not supplied.

## Deployment blockers
1. Exact complete active deployment169 source and independently verified rollback bytes are not available to this reviewer.
2. Full actual current NeoIn /wake handler and receiver source parity not verified.
3. Reference orchestration is Python/SQLite; the active Neon function runtime is Node.js 24. Shared durable CAS and concurrency across actual instances require integration, not just fixtures.
4. Live evidence, authenticated routes, provider authorization, included quotas, worker identities, accepted/read-back tasks, and independently verified repair/restart are not established by fixtures.
5. Scheduled live 10-minute cycles and 24-hour new-version observation are pending actual deployment; old v169 logs cannot establish new-version stability.
6. Canonical Page replacement does not prove all agents, templates, automations, or running code have switched.

**Release disposition: HOLD_DEPLOYMENT.** Passing fixtures establish only the exact tested local source behavior. The QA matrix lists every rule and scenario for subsequent independent live acceptance.
