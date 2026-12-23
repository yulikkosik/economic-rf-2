# CORE62-DOT2-NATIVE-03 — isolated native fixture result

23 December 2026, Kyiv. Started 13:38:22.213; PostgreSQL configure completed 13:39:49; source build and exact test suite completed 13:40:54. No paid services or changes to the default branch, real databases, triggers or permissions.

- Exact archive: `e73219f0e2df64acf47e40b5e384b33edda20291`, `core62-pg-local/`; 18 files, all 17 manifest digests checked before and after. `runtime_verified=false`, `activate_authorized=false` unchanged.
- PostgreSQL 18.7 source: [official tarball](https://ftp.postgresql.org/pub/source/v18.7/postgresql-18.7.tar.bz2), 23,155,657 bytes, SHA256 `441dfae4280cae3e0425e5f876f80559fb0731c140f1aae22b3e5a54d0411bfd` matched independent published checksum. Local unprivileged build on Debian 13 amd64, gcc, configure `--without-icu --without-readline --without-zlib`, `make -j6`, install to isolated staging directory. Build dependencies bison 3.8.2, flex 2.6.4, m4 1.4.19 individually checked against the Debian package index authenticated by the distribution's installed signing keys. No system install.
- `postgres --version` and `initdb --version`: PostgreSQL 18.7. Local executable SHA256 postgres `827aecf6a1a1727bbb0a824989ab92c564d7aaa3061afb032b0c7a511f19413c`; initdb `673e3764b57ea74037230af7c9d26c7caf5e9cae64fc92bf968dacc18678f562`.
- Exact archive test suite called in clean environment with staged runtime; 25/25 tests, 0 skips, 0 failures/errors, test time 5.139s. Raw local test log SHA256 `94e2fb26ae0f6bb4393ba5e6db36a36511321109a26327ef573fc882a26f90c6`. Below is an excerpt of the output with the local interpreter path redacted; it is not the raw log.

**Scope:** PASS_NATIVE_LOCAL_FIXTURE on this cloud host only. The archive's tests use disposable local clusters and single-user PostgreSQL. Independent authenticated live server sessions, production deployment, rollback/activation in real data and GitHub Actions route remain unverified. No workflow installed or run. This evidence does not authorize production activation.

```text
test_native_migration_fn_boundaries (test_atomic_migration.AtomicNativeTests.test_native_migration_fn_boundaries) ... ok
test_native_owner_wrapper (test_atomic_migration.AtomicNativeTests.test_native_owner_wrapper) ... ok
test_owner_module_pin_tamper (test_atomic_migration.AtomicNativeTests.test_owner_module_pin_tamper) ... ok
test_independent_atomic_source_import (test_atomic_migration.AtomicSourceImportTests.test_independent_atomic_source_import) ... ok
test_changed_bytes_without_manifest (test_bundle.BundleTests.test_changed_bytes_without_manifest) ... ok
test_coherent_forged_sql_with_rehashed_manifest (test_bundle.BundleTests.test_coherent_forged_sql_with_rehashed_manifest) ... ok
test_deterministic (test_bundle.BundleTests.test_deterministic) ... ok
test_duplicate (test_bundle.BundleTests.test_duplicate) ... [local Python stdlib]/zipfile/__init__.py:1650: UserWarning: Duplicate name: 'README.md'
  return self._open_to_write(zinfo, force_zip64=force_zip64)
ok
test_forged_trailer_prefix (test_bundle.BundleTests.test_forged_trailer_prefix) ... ok
test_manifest_forgery (test_bundle.BundleTests.test_manifest_forgery) ... ok
test_original_pin (test_bundle.BundleTests.test_original_pin) ... ok
test_traversal_extra (test_bundle.BundleTests.test_traversal_extra) ... ok
test_actual_three_backend_lifecycle (test_lifecycle.LifecycleTests.test_actual_three_backend_lifecycle) ... ok
test_bad_stage_pointer (test_native_runner.ClassifierTests.test_bad_stage_pointer) ... ok
test_error_then_pass (test_native_runner.ClassifierTests.test_error_then_pass) ... ok
test_exact_positive (test_native_runner.ClassifierTests.test_exact_positive) ... ok
test_missing_duplicate_and_echo (test_native_runner.ClassifierTests.test_missing_duplicate_and_echo) ... ok
test_negative_exact (test_native_runner.ClassifierTests.test_negative_exact) ... ok
test_negative_pass_marker_injected (test_native_runner.ClassifierTests.test_negative_pass_marker_injected) ... ok
test_negative_wrong_or_extra (test_native_runner.ClassifierTests.test_negative_wrong_or_extra) ... ok
test_nonzero (test_native_runner.ClassifierTests.test_nonzero) ... ok
test_pinned_schema_tamper (test_native_runner.ClassifierTests.test_pinned_schema_tamper) ... ok
test_source_symlink_denied (test_native_runner.ClassifierTests.test_source_symlink_denied) ... ok
test_cleanup (test_native_runner.NativeTests.test_cleanup) ... ok
test_native_positive_and_negative (test_native_runner.NativeTests.test_native_positive_and_negative) ... ok

----------------------------------------------------------------------
Ran 25 tests in 5.139s

OK
Discovered tests: 25
25/25 exact source fixture, no skips; independent live sessions NOT verified; activation=false
```
