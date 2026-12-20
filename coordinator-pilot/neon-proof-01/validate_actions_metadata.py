"""Offline schema/correlation of sanitized GitHub metadata; not an API or runtime proof."""
import argparse
import json
import re
import sys
from pathlib import Path

REPO = "yulikkosik/economic-rf-2"
BRANCH = "dot/neon-proof-run-01"
ROLES = ("writer", "verifier")
ROSTER = {"run_id", "run_attempt", "job_id", "head_sha"}


class Denied(ValueError):
    pass


def require(check, reason):
    if not check:
        raise Denied(reason)


def exact(value, fields):
    return type(value) is dict and set(value) == set(fields)


def positive(value):
    return type(value) is int and 0 < value < 2**63


def unique(pairs):
    obj = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError("duplicate key")
        obj[key] = val
    return obj


def verify_role(role, expected, evidence):
    require(exact(expected, ROSTER), role + "_expected_shape")
    require(all(positive(expected[k]) for k in ("run_id", "run_attempt", "job_id"))
            and expected["run_attempt"] == 1
            and type(expected["head_sha"]) is str
            and re.fullmatch(r"[a-f0-9]{40}", expected["head_sha"])
            and expected["head_sha"] != "0" * 40, role + "_expected_format")
    require(exact(evidence, ("run", "job", "attempt_job_source")), role + "_evidence_shape")
    run, job, context = (evidence[k] for k in ("run", "job", "attempt_job_source"))
    require(exact(run, ("repository", "head_repository", "id", "run_attempt", "head_sha",
                        "head_branch", "path", "event", "status", "conclusion")), role + "_run_shape")
    require(exact(job, ("id", "run_id", "head_sha", "name", "run_url", "status", "conclusion")),
            role + "_job_shape")
    require(exact(context, ("repository", "run_id", "run_attempt")), role + "_attempt_source_shape")
    require(run["repository"] == run["head_repository"] == context["repository"] == REPO,
            role + "_repository")
    require(run["event"] == "push" and run["head_branch"] == BRANCH
            and run["path"] in (f".github/workflows/neon-proof-{role}-01.yml",
                                 f".github/workflows/neon-proof-{role}-01.yml@{BRANCH}"),
            role + "_workflow_scope")
    require(all(positive(n) and n == expected["run_id"]
                for n in (run["id"], job["run_id"], context["run_id"])), role + "_run_id")
    require(all(positive(n) and n == expected["run_attempt"]
                for n in (run["run_attempt"], context["run_attempt"])), role + "_attempt")
    require(run["head_sha"] == job["head_sha"] == expected["head_sha"], role + "_head_sha")
    require(positive(job["id"]) and job["id"] == expected["job_id"] and job["name"] == role
            and job["run_url"] == f"https://api.github.com/repos/{REPO}/actions/runs/{expected['run_id']}",
            role + "_job_binding")
    require(run["status"] == job["status"] == "completed"
            and run["conclusion"] == job["conclusion"] == "success", role + "_not_completed_success")
    return dict(expected)


def validate(doc):
    require(exact(doc, ("expected", "github")), "input_shape")
    require(exact(doc["expected"], ROLES) and exact(doc["github"], ROLES), "pair_shape")
    checked = {role: verify_role(role, doc["expected"][role], doc["github"][role]) for role in ROLES}
    for key in ("run_id", "job_id"):
        require(checked["writer"][key] != checked["verifier"][key], "roles_reuse_" + key)
    return checked


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--expected", required=True, help="independent reviewed expectation JSON")
    args = cli.parse_args()
    out = {"runtime_verified": False, "neon_identity_verified": False}
    code = 2
    try:
        raw = sys.stdin.buffer.read(16385)
        with Path(args.expected).open("rb") as stream:
            desired = stream.read(4097)
        if not 0 < len(raw) <= 16384 or not 0 < len(desired) <= 4096:
            raise ValueError("size")
        out.update(result="offline_github_metadata_consistent",
                   github=validate({"expected": json.loads(desired.decode("utf-8"), object_pairs_hook=unique),
                                    "github": json.loads(raw.decode("utf-8"), object_pairs_hook=unique)}))
        code = 0
    except Denied as error:
        out.update(result="denied", reason=str(error))
    except (OSError, ValueError, RecursionError):
        out.update(result="denied", reason="malformed_input")
    print(json.dumps(out, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
