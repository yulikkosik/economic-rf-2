"""Readiness-only verification. Never reserve or write a V7 document."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "runtime"
EXPECTED = {
    "core.py": "680624d3c95104e941d8e5e2f34aa3cb0d9b1c63e9676d77926f03958d6472ac",
    "github_store.py": "3ca7a7ac69ad87fb7e34bf412bc2902d004541112b708ff42e0c1cce65b7840a",
}
FIXTURE_BLOB = "093ca0271eb434a58340dc039ada75e3640cafb9"


def verify(condition, label):
    if not condition:
        raise SystemExit(label)
    print("PASS " + label)


def check(fixture):
    manifest = json.loads((ROOT / "manifest.json").read_bytes())
    verify(manifest["sha256"] == EXPECTED and set(manifest["supported_v7"]) == {"legacy", "dot-slot"},
           "manifest declares exact compatible runtime")
    for name, expected in EXPECTED.items():
        verify(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected,
               "versioned bytes verified " + name)
    sys.path.insert(0, str(ROOT))
    from core import InvalidState, migrate_v7_for_dot_pilot, validate_v7
    import github_store
    verify(Path(github_store.__file__).resolve() == ROOT / "github_store.py",
           "loaded the same pinned sandbox adapter without network access")
    raw = fixture.read_bytes()
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    verify(actual == FIXTURE_BLOB, "immutable current legacy fixture verified")
    legacy = json.loads(raw)
    validate_v7(legacy)
    verify("dot" not in legacy["plans"], "legacy format read without migration")
    expanded = migrate_v7_for_dot_pilot(legacy)
    validate_v7(expanded)
    verify("dot" in expanded["plans"] and
           {k: expanded["plans"][k] for k in legacy["plans"]} == legacy["plans"] and
           expanded["history"] == legacy["history"], "extended form read; slots and history preserved")
    invalid = dict(expanded)
    invalid["history"] = False
    try:
        validate_v7(invalid)
    except InvalidState:
        print("PASS corrupt fixture rejected")
    else:
        raise SystemExit("corrupt fixture unexpectedly accepted")
    verify(fixture.read_bytes() == raw, "no fixture write and no dispatch")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(2)
    check(Path(sys.argv[1]))
