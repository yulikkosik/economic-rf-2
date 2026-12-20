# Rollback-only PostgreSQL 18.7 preflight

This separate rehearsal tests one **disposable, network-isolated** PostgreSQL 18.7 container. Do not apply the SQL to a managed Neon project. No actual Neon, work data, secrets or notification transport is involved.

1. Pin the exact reviewed DDL blob and assert the database starts empty of fixture roles, schema, relations and routines. Use the same PostgreSQL version as the prior **committed** disposable run, but do not reuse its database.
2. Open the reviewed SQL transaction, omit **only** its final `COMMIT`. Call the fixture claim routine as its local role and observe exactly one row inside the transaction. Inject a bounded division-by-zero error, require PostgreSQL SQLSTATE `22012` and a completed explicit rollback. No writer state is committed.
3. Read back the four catalog counts through a fresh, distinct backend after the writer exits; all must be zero. If identity, errors, transaction outcome or residue are ambiguous, stop and report. A green rollback run is not permission to alter any live object; no automatic retry or cleanup of an existing database.
