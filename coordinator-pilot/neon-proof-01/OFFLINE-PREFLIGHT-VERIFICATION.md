# Offline verification of the protected writer handoff preflight

Pinned candidate: `cf5e334fbc9a0523e356a6f1651adef0d116cf6b`. Tested the exact validator through Node CLI and parsed the inactive workflow as YAML, with no network requests, database access or GitHub token.

1. CLI boundary: matching synthetic completed evidence accepted; actual metadata of waiting writer run 50872107831 rejected; missing file, malformed JSON, oversized metadata, and invalid jobs document rejected with nonzero exits and no private input in diagnostics. Six cases passed.
2. Wiring boundary: the scoped scratch ref and read-only permissions remain fixed. The metadata preflight pins the Git blob, runs before any Neon secret binding and has no ignore-failure branch. All shell steps passed syntax checks. This is static verification; the test did not contact GitHub from a workflow.

Acceptance of run metadata is not a claim that the writer output is trustworthy by itself, nor does it replace reading the receipt independently. The existing protected writer is still waiting for independent GitHub review. No workflow was activated by these checks.
