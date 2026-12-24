# Shared memory reader — compatibility pilot

This repository is public. The authoritative memory remains in the user's authorized shared workspace; this branch contains only a metadata reference, not the private memory itself.

For any authorized reader (Copilot, Gemini, Codex, or other coding assistants):

1. Read `capsule-reference.json` from the same revision of this directory. Record its `canonical_revision_sha256`.
2. Through your own authorized workspace access, retrieve the corresponding current capsule and its rules. Do not ask another account for credentials, copy private content here, or infer access from this public file.
3. Compare the exact revision and read the current task evidence. If the workspace revision has advanced, use the latest authorized record; do not treat this snapshot as current by assumption.
4. Report the following fields to the user or their authorized private workspace, not this public branch: reader name, actual read time, capsule revision, source actually read, number of verified records and status. `PASS_OWN_READ` requires actual authorized content read; `PARTIAL_REFERENCE_ONLY` means this public reference only; `HOLD_NO_AUTHORIZED_ACCESS` means no access. Never report another service's result as your own.

This document is a manual, read-only compatibility test. It performs no dispatch, automation, network request, write, or model invocation. Do not run or configure a trigger from it.
