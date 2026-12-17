"""One fixed offline fixture; not a model or GitHub event receiver."""
import hashlib
import json
import os
import sqlite3
import sys
import uuid
from pathlib import Path

EXPECTED = {"issue": 64, "request_id": "DOT-ENGIE-EXEC-01", "recipient": "engie",
            "operation": "add", "operands": [123456779, 987654321]}

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)

def sha(value):
    return hashlib.sha256(canonical(value).encode("ascii")).hexdigest()

def strict_pairs(items):
    data = {}
    for key, val in items:
        if key in data:
            raise ValueError("duplicate key")
        data[key] = val
    return data

def process(raw, storage):
    if len(raw) > 1024:
        raise ValueError("oversized input")
    request = json.loads(raw, object_pairs_hook=strict_pairs)
    if canonical(request) != canonical(EXPECTED):
        raise ValueError("wrong ID, recipient, issue, operation or operands")
    with sqlite3.connect(storage, timeout=5, isolation_level=None) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS result (request TEXT PRIMARY KEY, receipt TEXT NOT NULL)")
        stored = db.execute("SELECT receipt FROM result WHERE request=?", (request["request_id"],)).fetchone()
        if stored:
            receipt = json.loads(stored[0], object_pairs_hook=strict_pairs)
            proof = receipt.pop("result_sha256")
            if (sha(receipt) != proof or receipt["request_sha256"] != sha(request)
                    or receipt["request_id"] != request["request_id"]):
                raise sqlite3.DatabaseError("invalid stored result")
            db.commit()
            return {"status": "duplicate", "request_id": request["request_id"],
                    "run_id": receipt["run_id"], "result_sha256": proof}
        receipt = {"request_id": request["request_id"], "request_sha256": sha(request),
                   "run_id": str(uuid.uuid4()), "backend": "offline-deterministic-sqlite",
                   "value": sum(request["operands"])}
        receipt["result_sha256"] = sha(receipt)
        db.execute("INSERT INTO result VALUES (?,?)", (request["request_id"], canonical(receipt)))
        db.commit()
        return {"status": "created", "result": receipt}

if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit("no command arguments accepted")
    os.umask(0o077)
    try:
        print(canonical(process(sys.stdin.buffer.read(1025), Path("results.sqlite"))))
    except (ValueError, RecursionError):
        print('{"status":"rejected"}')
        sys.exit(2)
    except (sqlite3.Error, OSError, KeyError, TypeError):
        print('{"status":"unknown","retry":false}')
        sys.exit(3)
