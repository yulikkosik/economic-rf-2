"""Build a deterministic candidate archive, excluding all queue state."""
from hashlib import sha256
import argparse
import json
from pathlib import Path
import zipfile

INPUT_RUN = 50181394679
PATCH_SHA = "42652301615c1349b4f7688090c6391369060c7afa1a5939498a7126113b6401"
PATCH_COMMIT = "5e60213ad9a01881e47569dbac04843af0ddaf10"
FILES = ("core.py", "github_store.py")

def build(src, dest):
    code = {k: (src / k).read_bytes() for k in FILES}
    manifest = {
        "status": "isolated-candidate",
        "source_run": INPUT_RUN,
        "migration_commit": PATCH_COMMIT,
        "migration_sha256": PATCH_SHA,
        "supported_v7": ["legacy", "dot-slot"],
        "sha256": {k: sha256(v).hexdigest() for k, v in sorted(code.items())},
    }
    manifest_bytes = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_STORED) as f:
        for k, v in sorted(dict(code, **{"manifest.json": manifest_bytes}).items()):
            info = zipfile.ZipInfo(k)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            f.writestr(info, v)

if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("source", type=Path)
    a.add_argument("archive", type=Path)
    ns = a.parse_args()
    build(ns.source, ns.archive)
