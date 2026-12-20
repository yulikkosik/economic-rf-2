# CORE-1: isolated Neon writer/verifier draft
These files are inert. Do not install or dispatch them together. No Neon access or
GitHub runner execution is established by these files.

1. Confirm the two pre-existing, exact-ref GitHub environments have their own
   protected `NEON_PROOF_HOST`, `NEON_PROOF_DB`, `NEON_PROOF_PASSWORD` entries,
   with a separate SQL role password per environment, no repository-level
   fallbacks, required independent review, and no bypass. Target the existing
   test database only; do not edit main, production, or roles.
2. Use a fresh public synthetic 128-bit nonce for this pair. Only after approved
   review, apply the writer draft to the existing registered workflow path
   `.github/workflows/dot-core-native-readiness.yml` on `dot/neon-proof-run-01`.
   Set the protected environment's expected workflow SHA to that reviewed commit,
   its exact phase tag and nonce. Use the demonstrated broker with the exact
   reviewed SHA and a single POST. The deploy reviewer checks the resulting
   exact writer run ID and phase, the broker receipt, bot/attempt/ref/SHA,
   and that only one protected job can release secrets.
3. Require completed success, one committed actual synthetic row and safe
   receipt hash. For any unknown commit/timeout/duplicate, stop and reconcile
   read-only without retrying. Public control values are not DB evidence.
4. Review and apply only the verifier draft as a distinct scratch SHA at the same
   registered path. Set its exact SHA, same nonce, writer workflow SHA, writer run
   ID, receipt hash and verifier phase tag. Dispatch once via the tested route.
   Before approving, check exact verifier run and trusted broker receipt. The bot
   actor ID alone does not identify which workflow was the broker.
5. Verifier must observe the same receipt directly in Neon, reject a valid INSERT
   with SQLSTATE 42501, roll back and show no probe row. Check both fresh run and
   job IDs are distinct, terminal successes, correct scopes and approved SHAs.

Reference no-DB approval demonstration: GitHub Actions run 50684513509.
It is not either live database run. This draft uses two independent workflow
revisions, checked-out probe commit 6380ed8393bd31b981fa17051c931941bf249c5a,
the pre-existing protected scratch ref, and no main edits.
