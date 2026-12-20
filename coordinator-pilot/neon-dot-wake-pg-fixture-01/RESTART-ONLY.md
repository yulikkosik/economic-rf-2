# Committed unknown-outcome restart rehearsal

Different from the rollback-only rehearsal: this test commits one synthetic claim and its unknown-outcome state before stopping the disposable PostgreSQL 18.7 container. It starts the same container and volume again, verifies a new host PID and postmaster start time with the same database system identity, then checks the original hold from a fresh distinct SQL login. The mock verifier reconciles once; exact replay has no new effect and the original claim remains the only row.

Run only in the narrowly scoped public-repo test workflow or an explicitly approved disposable local Docker environment. It uses a pinned official image, network none, synthetic socket roles and no real send. A failure or unclear result is not permission to rerun or mutate a live database.

This proves continuity across a **clean restart of one local container and volume**. No database crash, loss of volume, Neon managed branch, cross-host durability, remote receipt verification, workload activation or production authorizations are assessed.
