# CORE62 final local PostgreSQL candidate (offline fixtures; HOLD for activation)

This source-only exact bundle includes corrected combined SQL, the independently checked prior import/backfill sources as provenance only, and the coherent atomic migration module. The prior `backfill.sql` and `import_gate.sql` must NOT be installed separately beside `atomic_migration.sql`: it already includes their revised implementations, plus the owner-only transaction wrapper.

Verify the supplied archive using the independently transmitted ZIP SHA256 (not a hash computed from the untrusted archive itself). Check the manifest and exact file bytes with a separately trusted copy of `package_builder.py`, then unpack the allowlisted sources. The fixture runner requires the existing local staged PostgreSQL 18.7 binary (canonical absolute `pg18-local` directory); runtime/binaries, databases, logs and credentials are deliberately excluded. Only disposable single-user backend testing is authorized, no listening sockets, remote connections or production operations.

```
python package_builder.py verify /path/to/archive.zip --sha256 <trusted-pin>
CORE62_TEST_STAGE=/absolute/path/pg18-local python -m unittest -q
```

The wrapper combines backfill and full-ledger validation in one transaction with an explicit dedicated NOLOGIN owner and exact immutable source/complete historical pins. This local fixture does NOT prove actual source freeze, independent trustworthy complete historical capture, separate authenticated concurrent sessions, production role setup or cutover. Prior schema could discard historical positive receipt evidence, so independently authenticated complete history is mandatory; missing/conflicting data remains HOLD, not repaired or synthesized. No production activation is authorized.

Fixture tests include exact native owner ACL (positive; four adverse grants), strict output classifier, full corrected lifecycle across three standalone backend restarts (late conflicting positive/closure replay denied), and archive tamper rejection. The lifecycle role setup is derived from the earlier exact fixture; source SQL is independently fixed-pinned.

The independent atomic migration SQL source import fixture is included byte-exact as `run_atomic_migration.py` and exercised by unittest. It uses actual distinct source/target databases inside one fresh disposable local cluster, and proves full-pin rollback, preserved source, exact committed restart and administrative/worker denial. It does not prove a live database migration.
