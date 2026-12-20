"""Inert #65 envelope check. Not transport or live authorization."""
import hashlib
import json
from pathlib import Path
import re
import sys

MAX_BYTES = 1024
TASK_ID = "DOT-ENGIE-ROLE-SMOKE-02"  # Existing historical read-only fixture only.
SHA = re.compile(r"[0-9a-f]{64}")
FIELDS = {"task_id", "task_sha256"}


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def envelope(raw):
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("invalid input length")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if (type(value) is not dict or set(value) != FIELDS
            or value["task_id"] != TASK_ID
            or type(value["task_sha256"]) is not str
            or not SHA.fullmatch(value["task_sha256"])):
        raise ValueError("wrong envelope")
    return value


def main(argv):
    try:
        if len(argv) != 2 or not SHA.fullmatch(argv[1]):
            raise ValueError("trusted pin required")
        # Both arguments must come from reviewed workflow constants, never from a caller.
        with Path(argv[0]).open("rb") as stream:
            approval = stream.read(MAX_BYTES + 1)
        if len(approval) > MAX_BYTES or hashlib.sha256(approval).hexdigest() != argv[1]:
            raise ValueError("approval pin mismatch")
        if envelope(approval) != envelope(sys.stdin.buffer.read(MAX_BYTES + 1)):
            raise ValueError("approval and request differ")
    except (OSError, ValueError, RecursionError):
        print('{"result":"denied"}', file=sys.stderr)
        return 2
    print('{"result":"fixture_binding_only","identity_verified":false,'
          '"durable_claim":false,"launch_authorized":false}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
