"""Adapt exact NEON-PROOF-01 stdout excerpts; never attest runtime.

Inputs are two files with the two reviewed step stdout lines (probe JSON then
printf summary; optionally each carries a native UTC log prefix), one separately
verified run-evidence sidecar, and the independently approved expected target.
The caller must curate the two lines from the actual step, not echoed commands.

No output proves GitHub/Neon identity. The separately curated sidecar must provide
the actual run conclusion/source/target and hash of each exact excerpt, from
independent evidence, never from a workflow input, expected target or another run.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

SPEC = importlib.util.spec_from_file_location(
    "proof_validator", Path(__file__).with_name("validate_proof_metadata.py"))
PROOF = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROOF)

PROBE_FIELDS = {"probe", "role", "nonce_sha256", "receipt_sha256"}
WRITER_FIELDS = PROBE_FIELDS | {"committed"}
VERIFIER_FIELDS = PROBE_FIELDS | {"rows_before", "rows_after", "probe_rows_before",
                                "probe_rows_after", "denied_sqlstate"}
SIDECAR_FIELDS = {"run_id", "conclusion", "source_sha", "backend", "role",
                  "step_excerpt_sha256"} | set(PROOF.TARGET_IDS)
UTC_PREFIX = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z ")


class Denied(ValueError):
    """Fixed public diagnostic, never a raw record."""


def need(condition, reason):
    if not condition:
        raise Denied(reason)


def fields(obj, expected, prefix):
    need(type(obj) is dict, prefix + "_schema")
    missing = expected - obj.keys()
    need(not missing, prefix + "_missing:" + ",".join(sorted(missing)))
    need(obj.keys() == expected, prefix + "_unexpected_field")


def read_bytes(file):
    with Path(file).open("rb") as stream:
        raw = stream.read(4097)
    need(0 < len(raw) <= 4096, "invalid_input_size")
    return raw


def read_json(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=PROOF.unique)


def adapt(raw, role, side):
    fields(side, SIDECAR_FIELDS, role + "_sidecar")
    need(side["role"] == "neon_proof_" + role, role + "_sidecar_identity_mismatch")
    need(side["step_excerpt_sha256"] == hashlib.sha256(raw).hexdigest(), role + "_excerpt_hash_mismatch")
    lines = [UTC_PREFIX.sub("", line) for line in raw.decode("utf-8").splitlines()]
    need(len(lines) == 2, role + "_missing_or_extra_stdout")
    probe = read_json(lines[0].encode("utf-8"))
    fields(probe, WRITER_FIELDS if role == "writer" else VERIFIER_FIELDS, role + "_probe")
    need(probe["probe"] == "NEON-PROOF-01" and probe["role"] == side["role"],
         role + "_probe_identity_mismatch")
    if role == "writer":
        summary = re.fullmatch(r"Writer control run=([1-9][0-9]{0,19})", lines[1])
    else:
        summary = re.fullmatch(
            r"Independent verifier run=([1-9][0-9]{0,19}); approved writer control run=([1-9][0-9]{0,19})",
            lines[1])
    need(summary is not None, role + "_summary_missing_or_invalid")
    need(summary[1] == side["run_id"], role + "_summary_run_mismatch")

    # Control run IDs corroborate the independent records, never create them.
    # Explicit disjoint fields prevent any log/sidecar override.
    normalized = {key: side[key] for key in SIDECAR_FIELDS - {"step_excerpt_sha256"}}
    normalized.update({key: value for key, value in probe.items() if key not in {"probe", "role"}})
    return normalized, summary[2] if role == "verifier" else None


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("writer_excerpt")
    cli.add_argument("verifier_excerpt")
    cli.add_argument("--trusted-sidecar", required=True)
    cli.add_argument("--expected-target", required=True)
    args = cli.parse_args()
    try:
        sidecar = read_json(read_bytes(args.trusted_sidecar))
        fields(sidecar, {"writer", "verifier"}, "sidecar")
        writer, _ = adapt(read_bytes(args.writer_excerpt), "writer", sidecar["writer"])
        verifier, approved_run = adapt(read_bytes(args.verifier_excerpt), "verifier", sidecar["verifier"])
        need(approved_run == writer["run_id"], "verifier_writer_control_mismatch")
        expected = read_json(read_bytes(args.expected_target))
        fields(expected, set(PROOF.TARGET_IDS), "expected_target")
        try:
            PROOF.validate(writer, verifier, expected)
        except ValueError:
            raise Denied("normalized_metadata_rejected") from None
    except Denied as error:
        print(json.dumps({"result": "denied", "reason": str(error), "runtime_verified": False}), file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        print('{"result":"denied","reason":"missing_or_malformed_file","runtime_verified":false}', file=sys.stderr)
        return 2
    print('{"result":"synthetic_metadata_consistent","runtime_verified":false}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
