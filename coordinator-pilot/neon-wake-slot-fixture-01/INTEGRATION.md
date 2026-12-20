# Second Neon item 4 package: integration and uncertain delivery
Inert review material only. The current deployment, cron, secrets, and all live data are unchanged.

- Units 1–3: confirmed incumbent deployment 2 and exact trigger metadata; searched reviewed candidates and official deployment reference; no bound incumbent ZIP/SHA or documented verified exact rollback found. A config-only redeploy reuses the latest code and is not a rollback to earlier code. Verify an exact recoverable incumbent artifact or an independently proven provider reactivation before replacing it. See [Neon deploy](https://neon.com/docs/compute/functions/deploy).
- Units 4–6: new SQLite CAS transition model binds invocation, generation, owner, lease, version and phase. A pre-arm crash does not imply send; uncertainty after arm is held; stale workers, wrong generation, delayed replies and incomplete lookups cannot release it. 16 transition tests.
- Units 7–9: new shadow entry verifies ingress and exact scheduled occurrence first, then separately requires fresh capacity bound to the same invocation, then calls a non-sending ledger stub. New SQLite fixture atomically reserves budget and slot: eight distinct occurrences competing for one admission produce exactly one reservation. Neither the JS fixture nor the simulation is a live capacity oracle.
- Unit 10: compare a later normal scheduler tick with the prior two dropped slots; use native logs and PR #63, do not produce any test comment. Preserve authenticated exact UTC occurrence through retries; do not infer it from request arrival. [Neon trigger delivery](https://neon.com/docs/compute/functions/triggers/overview).

Run locally: `node test_shadow_admission.mjs`; from `reconcile/`, run
`python -E -B test_reconciliation.py` and `python -E -B test_budget_shadow.py`.
No command deploys or sends. Time and auth decisions are mocked. The 120-second
freshness window in the shadow test is a demonstration value, not a published
production policy. Review actual delivery delay and independent admission
policy with operators before activating any equivalent integration.
