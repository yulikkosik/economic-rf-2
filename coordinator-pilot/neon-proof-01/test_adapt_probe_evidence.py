"""Offline end-to-end: actual probe CLI with a stub psql, then exact adapter CLI."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TARGET = {"neon_project_id": "project-fixture", "neon_branch_id": "br-fixture",
          "neon_database_id": "db-fixture"}
SOURCE = "6380ed8393bd31b981fa17051c931941bf249c5a"
RECEIPT = "2" * 64
NONCE = "1" * 32
WRITER_ID, VERIFIER_ID = "10001", "10002"

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    stub = folder / "psql"
    stub.write_text(
        "#!/bin/sh\n"
        'case "$PGUSER" in\n'
        f"neon_proof_writer) printf '%s\\n' STAGED:{RECEIPT} COMMITTED ;;\n"
        f"neon_proof_verifier) printf '%s\\n' OBSERVED:1:{RECEIPT}:0 DENIAL:42501 OBSERVED:1:{RECEIPT}:0 ;;\n"
        "*) exit 92 ;;\nesac\n", encoding="utf-8")
    stub.chmod(0o700)
    env = dict(os.environ, PATH=str(folder), NEON_PROOF_HOST="ep-fixture.eu-test-1.neon.tech",
               NEON_PROOF_DB="db_fixture", NEON_PROOF_PASSWORD="synthetic_not_a_credential")

    def probe(role):
        flags = [] if role == "writer" else ["--expected-receipt-hash", RECEIPT]
        p = subprocess.run([sys.executable, "-I", "-B", str(HERE / "probe.py"), role, "--nonce", NONCE] + flags,
                           env=env, capture_output=True, timeout=5, check=True)
        assert p.stderr == b""
        return p.stdout

    wprobe = probe("writer")
    vprobe = probe("verifier")
    wsummary = f"Writer control run={WRITER_ID}\n".encode()
    vsummary = f"Independent verifier run={VERIFIER_ID}; approved writer control run={WRITER_ID}\n".encode()
    wraw, vraw = wprobe + wsummary, vprobe + vsummary

    def side(role, raw, run_id):
        return dict(TARGET, role="neon_proof_" + role, backend="neon-fixture", source_sha=SOURCE,
                    conclusion="success", run_id=run_id, step_excerpt_sha256=hashlib.sha256(raw).hexdigest())

    wfile, vfile = folder / "writer.log", folder / "verifier.log"
    sidefile, targetfile = folder / "independent-evidence.json", folder / "expected-target.json"
    targetfile.write_text(json.dumps(TARGET), encoding="utf-8")
    counts = []

    def check(name, reason=None, writer=wraw, verifier=vraw, woverride=None, voverride=None, remove=None):
        wfile.write_bytes(writer)
        vfile.write_bytes(verifier)
        wside = dict(side("writer", writer, WRITER_ID), **(woverride or {}))
        vside = dict(side("verifier", verifier, VERIFIER_ID), **(voverride or {}))
        if remove is not None:
            (wside if remove[0] == "writer" else vside).pop(remove[1])
        sidefile.write_text(json.dumps({"writer": wside, "verifier": vside}), encoding="utf-8")
        p = subprocess.run([sys.executable, "-I", "-B", str(HERE / "adapt_probe_evidence.py"), str(wfile),
                            str(vfile), "--trusted-sidecar", str(sidefile), "--expected-target", str(targetfile)],
                           capture_output=True, text=True, timeout=6)
        if reason is None:
            assert p.returncode == 0 and not p.stderr, (name, p.returncode, p.stderr)
            assert json.loads(p.stdout) == {"result": "synthetic_metadata_consistent", "runtime_verified": False}
        else:
            assert p.returncode == 2 and not p.stdout, (name, p.returncode, p.stdout, p.stderr)
            assert json.loads(p.stderr) == {"result": "denied", "reason": reason, "runtime_verified": False}, name
        counts.append(name)
        print("PASS", name)

    def jsonline(body, change=None, remove=None):
        obj = json.loads(body)
        obj.update(change or {})
        if remove:
            obj.pop(remove)
        return (json.dumps(obj) + "\n").encode()

    def stamp(raw):
        return b"".join(b"2026-12-20T11:12:13.1234567Z " + line for line in raw.splitlines(keepends=True))

    check("exact real formats from both CLI roles")
    check("native log prefix format", writer=stamp(wraw), verifier=stamp(vraw))
    check("swapped probe roles", "writer_probe_missing:committed", writer=vprobe + wsummary)
    check("role mislabeled in same schema", "writer_probe_identity_mismatch",
          writer=jsonline(wprobe, {"role": "neon_proof_verifier"}) + wsummary)
    check("probe cannot override source", "writer_probe_unexpected_field",
          writer=jsonline(wprobe, {"source_sha": SOURCE}) + wsummary)
    check("sidecar cannot override receipt", "verifier_sidecar_unexpected_field",
          voverride={"receipt_sha256": RECEIPT})
    check("missing commit evidence", "writer_probe_missing:committed",
          writer=jsonline(wprobe, remove="committed") + wsummary)
    check("missing independent target", "writer_sidecar_missing:neon_database_id",
          remove=("writer", "neon_database_id"))
    check("missing independent source", "verifier_sidecar_missing:source_sha",
          remove=("verifier", "source_sha"))
    check("missing independent conclusion", "writer_sidecar_missing:conclusion",
          remove=("writer", "conclusion"))
    check("excerpt tampering", "writer_excerpt_hash_mismatch",
          woverride={"step_excerpt_sha256": "0" * 64})
    check("summary ID cannot override sidecar", "writer_summary_run_mismatch",
          writer=wprobe + b"Writer control run=333\n")
    check("writer control mismatch", "verifier_writer_control_mismatch",
          verifier=vprobe + f"Independent verifier run={VERIFIER_ID}; approved writer control run=333\n".encode())
    check("missing summary", "verifier_missing_or_extra_stdout", verifier=vprobe)
    check("two consistent wrong branches denied", "normalized_metadata_rejected",
          woverride={"neon_branch_id": "br-wrong"}, voverride={"neon_branch_id": "br-wrong"})
    check("failed writer conclusion denied", "normalized_metadata_rejected", woverride={"conclusion": "failure"})
    check("duplicate JSON key denied", "missing_or_malformed_file",
          writer=b'{"committed":true,' + wprobe[1:] + wsummary)
    print(f"PASS {len(counts)} probe-to-adapter CLI checks; psql stub only, no runtime verification")
