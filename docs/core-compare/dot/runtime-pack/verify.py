"""Test the unpacked runtime without a network backend or live state."""
import copy
import hashlib
import json
from pathlib import Path
import sys

from core import Coordinator, LocalFileBackend, ReservationConflict, migrate_v7_for_dot_pilot, validate_v7
import github_store

root = Path(sys.argv[1])
fixture = Path(sys.argv[2])
temp = Path(sys.argv[3])
assert root.resolve() == Path(github_store.__file__).resolve().parent
meta = json.loads((root / "manifest.json").read_bytes())
assert {p.name for p in root.iterdir() if p.is_file()} == {"core.py", "github_store.py", "manifest.json"}
for name, value in meta["sha256"].items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest() == value
raw = fixture.read_bytes()
legacy = json.loads(raw)
copy_before = copy.deepcopy(legacy)
validate_v7(legacy)
migrated = migrate_v7_for_dot_pilot(legacy)
validate_v7(migrated)
assert legacy == copy_before
assert migrate_v7_for_dot_pilot(migrated) == migrated
assert {k:v for k,v in migrated["plans"].items() if k!="dot"} == legacy["plans"]
assert migrated["history"] == legacy["history"]
for label, doc in [("legacy", legacy), ("dot-slot", migrated)]:
    f = temp / (label + ".json")
    f.write_text(json.dumps(doc), encoding="utf-8")
    b = LocalFileBackend.from_fixture(f, temp / (label + ".state"))
    c = Coordinator(b)
    try:
        c.reserve("dot", "DOT-RUNTIME-PACK-08-TEST", "docs/core-compare/dot/runtime-pack",
                  ["Read candidate archive"], source="manual", started_at="2026-12-18")
    except ReservationConflict:
        assert label == "legacy"
    else:
        assert label == "dot-slot"
        assert b.load().value["reservations_v7"]["plans"]["dot"]["id"] == "DOT-RUNTIME-PACK-08-TEST"
    print(f"PACKAGED {label} V7 PASS", flush=True)
assert fixture.read_bytes() == raw
print("Archived runtime has no fixture, state or credentials")
