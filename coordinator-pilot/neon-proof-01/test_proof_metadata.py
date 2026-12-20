"""$ python3 -I -B test_proof_metadata.py -- runs the real CLI on synthetic records."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

SOURCE = "6380ed8393bd31b981fa17051c931941bf249c5a"
SHARED = {"conclusion": "success", "source_sha": SOURCE, "backend": "neon-fixture",
          "nonce_sha256": "1" * 64, "receipt_sha256": "2" * 64}
TARGET = {"neon_project_id": "project-approved", "neon_branch_id": "br-approved",
          "neon_database_id": "db-approved"}
WRITER = dict(SHARED, **TARGET, role="neon_proof_writer", run_id="10001", committed=True)
VERIFIER = dict(SHARED, **TARGET, role="neon_proof_verifier", run_id="10002", denied_sqlstate="42501",
                rows_before=1, rows_after=1, probe_rows_before=0, probe_rows_after=0)
CASES = [
    ("consistent", WRITER, VERIFIER, 0),
    ("failed writer", dict(WRITER, conclusion="failure"), VERIFIER, 2),
    ("uncommitted writer", dict(WRITER, committed=False), VERIFIER, 2),
    ("failed verifier", WRITER, dict(VERIFIER, conclusion="failure"), 2),
    ("one run", WRITER, dict(VERIFIER, run_id=WRITER["run_id"]), 2),
    ("mismatched source", WRITER, dict(VERIFIER, source_sha="0" * 40), 2),
    ("unknown matching source", dict(WRITER, source_sha="0" * 40),
     dict(VERIFIER, source_sha="0" * 40), 2),
    ("mismatched backend", WRITER, dict(VERIFIER, backend="other-fixture"), 2),
    ("mismatched nonce", WRITER, dict(VERIFIER, nonce_sha256="3" * 64), 2),
    ("mismatched receipt", WRITER, dict(VERIFIER, receipt_sha256="3" * 64), 2),
    ("wrong SQLSTATE", WRITER, dict(VERIFIER, denied_sqlstate="25006"), 2),
    ("changed row count", WRITER, dict(VERIFIER, probe_rows_after=1), 2),
    ("boolean row count", WRITER, dict(VERIFIER, rows_before=True), 2),
    ("role swap", WRITER, dict(VERIFIER, role=WRITER["role"]), 2),
    ("duplicate input field", '{"role":"other",' + json.dumps(WRITER)[1:], VERIFIER, 2),
    ("oversized evidence", " " * 4097 + json.dumps(WRITER), VERIFIER, 2),
]
for field in TARGET:
    missing_writer = {key: value for key, value in WRITER.items() if key != field}
    missing_verifier = {key: value for key, value in VERIFIER.items() if key != field}
    CASES.extend([
        ("writer missing " + field, missing_writer, VERIFIER, 2),
        ("verifier missing " + field, WRITER, missing_verifier, 2),
        ("writer wrong " + field, dict(WRITER, **{field: "wrong"}), VERIFIER, 2),
        ("verifier wrong " + field, WRITER, dict(VERIFIER, **{field: "wrong"}), 2),
    ])
CASES.append(("matching evidence from wrong branch", dict(WRITER, neon_branch_id="br-other"),
              dict(VERIFIER, neon_branch_id="br-other"), 2))
SCRIPT = Path(__file__).with_name("validate_proof_metadata.py")
with tempfile.TemporaryDirectory() as folder:
    writer_file = Path(folder) / "writer.json"
    verifier_file = Path(folder) / "verifier.json"
    target_file = Path(folder) / "approved-target.json"
    checks = [(*case, TARGET) for case in CASES] + [
        ("independent expected target missing a field", WRITER, VERIFIER, 2,
         {"neon_project_id": "project-approved", "neon_branch_id": "br-approved"}),
        ("independent expected target wrong database", WRITER, VERIFIER, 2,
         dict(TARGET, neon_database_id="db-other")),
    ]
    for case, writer, verifier, code, expected_target in checks:
        target_file.write_text(json.dumps(expected_target), encoding="utf-8")
        writer_file.write_text(writer if isinstance(writer, str) else json.dumps(writer), encoding="utf-8")
        verifier_file.write_text(json.dumps(verifier), encoding="utf-8")
        proc = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT), str(writer_file), str(verifier_file),
                               "--expected-target", str(target_file)],
                              capture_output=True, text=True, timeout=5)
        assert proc.returncode == code, case
        assert json.loads(proc.stdout if code == 0 else proc.stderr) == {
            "result": "synthetic_metadata_consistent" if code == 0 else "denied",
            "runtime_verified": False,
        }, case
        assert not (proc.stderr if code == 0 else proc.stdout), case
        print("PASS", case)
print(f"PASS {len(checks)} CLI checks; no external proof obtained")
