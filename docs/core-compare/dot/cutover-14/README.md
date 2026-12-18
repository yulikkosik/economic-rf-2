# CORE-FIRST: cutover 14
## What the candidate actually does
- Replaces the old integration artifact producer path with a GitHub reusable readiness route in **this candidate branch**. Versioned source files are from runtime-pack-08; both hashes are enforced. There is no expiry dependency on artifact 17173624734 or 17200344864 at runtime. Do not restore the deleted legacy scheduler.
- Executes a read-only check of the current legacy-format V7 at the selected immutable snapshot. Creates an extended document only in process memory, verifies that existing slots and history are preserved, and verifies that an invalid document is rejected. It does not reserve, dispatch, or write. Default branch and the working branch are not altered.
- `native-readiness.yml.example` is a reviewable but uninstalled manual/hourly canary. It has no write permission, does not accept comments, and requires an explicit feature flag. For the real manual/scheduled proof: after separate approval, register it on a permitted default branch with compatible reusable route and test one manual and one scheduled execution there; only then consider a separate production dispatcher cutover.
- The unchanged `main` workflow still points at a missing reusable pathname on `engie-chat-sync`. **Do not transplant the isolated reusable directly to the working branch**: it is only a read-only canary and not the economic dispatcher.
## Current known reader and writer boundaries
| Component | Evidence and gate |
|---|---|
| `engie-chat-sync/.github/workflows/dot-core-integration-launch.yml` | Confirmed producer for the old artifact; candidate substitutes checked-in compatible bytes. Recheck every consumer binding before live promotion. |
| Old runtime 50181394679 | Independent COMPUTE-13 reproduces rejection of extended V7. Never roll back to it after schema migration. Existing isolated consumers stay parked and are not proof of live compatibility. |
| `dot-persistent-acceptance.yml`, #65 | Their published proof processes a separate SQLite receipt; not authorizing a V7 write. |
| GitHub server test #62 | Authenticated write/read established only on the old sandbox; no live credentials/scope were exercised, and lease-bound remote changes stay fail-closed. |
| Android / Engie | ANDROID-0156 is active. Explicit readiness to stop and reconcile writes must be confirmed, not inferred from absence of recent commits. |
| Dot / comments | Coordination journal and test sandbox only. Do not turn the cloud computer into another V7 writer. |
| Copilot, Gemini, manual or external clients | No proof that all external write access is absent. Verify with coordinator; if any identity cannot be inventoried, do not switch schema. |
| Archived Astra queue | Known incompatible. Keep it disabled; never restore it for the cutover. |
## Reversible order
1. Independently review candidate bytes, clean diff and read-only GitHub run. Verify active workflow definitions and current write ownership, including any manual clients.
2. Where approved, test the native canary with permissions read-only and no economic side effects. Prove one real manual event and one real scheduled event separately.
3. Before migration, pin the fresh working commit and V7 blob, make a verified backup, quiesce writers with their acknowledgments and reconcile in-flight intents. First deploy the compatible reader **without changing V7**; verify all readers on the old format.
4. Only under the separately approved scope and Rev-check window, apply one conditional update and immediately confirm by fresh read. No force, no blind retries. If expected rev changed, cancel the window.
5. On rollback: stop new intake, preserve receipts and keep the compatible reader. Reverse config only. Do not replace current state with an old copy if a new reservation, receipt or unknown effect exists. Reconcile and obtain fresh approvals before any data downgrade.
