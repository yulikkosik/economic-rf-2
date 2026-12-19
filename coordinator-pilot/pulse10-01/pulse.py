#!/usr/bin/env python3
"""PULSE10-01: finite, offline synthetic queue observer. No dispatch callbacks."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

DEFAULT_INTERVAL = 600
MAX_QUEUE_BYTES = 8192


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate queue field")
        result[key] = value
    return result


def observe(queue):
    with queue.open("rb") as source:
        raw = source.read(MAX_QUEUE_BYTES + 1)
    if not 0 < len(raw) <= MAX_QUEUE_BYTES:
        raise ValueError("invalid queue byte count")
    document = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    if type(document) is not dict or set(document) != {"kind", "tasks"} or document["kind"] != "synthetic":
        raise ValueError("only the synthetic queue schema is supported")
    tasks = document["tasks"]
    if type(tasks) is not list or len(tasks) > 32:
        raise ValueError("invalid queue size")
    seen = set()
    ready = 0
    for task in tasks:
        if type(task) is not dict or set(task) != {"id", "status"}:
            raise ValueError("invalid synthetic task")
        key, status = task["id"], task["status"]
        if (type(key) is not str or not re.fullmatch(r"SYN-[0-9A-Z-]{1,32}", key)
                or key in seen or status not in ("ready", "waiting", "done")):
            raise ValueError("invalid synthetic task fields")
        seen.add(key)
        ready += status == "ready"
    return hashlib.sha256(raw).hexdigest(), ready


def tick(db, queue, interval, now):
    if db.resolve() == queue.resolve() or (db.exists() and db.samefile(queue)):
        raise ValueError("state and queue must be different files")
    digest, ready = observe(queue)
    slot = now // interval * interval
    connection = sqlite3.connect(db, timeout=5, isolation_level=None)
    try:
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS slots (interval INTEGER NOT NULL, slot INTEGER NOT NULL, "
            "digest TEXT NOT NULL, ready INTEGER NOT NULL, PRIMARY KEY(interval,slot))")
        row = connection.execute(
            "SELECT digest,ready FROM slots WHERE interval=? AND slot=?", (interval, slot)).fetchone()
        if row is None:
            connection.execute("INSERT INTO slots VALUES(?,?,?,?)", (interval, slot, digest, ready))
            status = "recorded"
        elif row == (digest, ready):
            status = "already_recorded"
        else:
            raise ValueError("queue changed within an already recorded slot; no overwrite")
        connection.execute("COMMIT")
    finally:
        connection.close()
    print(json.dumps({"slot": slot, "interval_seconds": interval, "status": status,
                      "ready": ready, "queue_sha256": digest, "dispatches": 0}, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="local SQLite state file")
    parser.add_argument("--queue", type=Path, required=True, help="read-only synthetic JSON fixture")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL)
    parser.add_argument("--ticks", type=int, default=1, help="finite count; default one")
    parser.add_argument("--simulate-start", type=int, help="epoch seconds; never sleep in this mode")
    args = parser.parse_args()
    if (not 1 <= args.interval <= 86400 or not 1 <= args.ticks <= 10
            or (args.simulate_start is not None and not 0 <= args.simulate_start <= 253402214400)):
        parser.error("out-of-bounds interval, tick count, or simulated time")
    start = time.monotonic()
    try:
        for index in range(args.ticks):
            if args.simulate_start is None:
                time.sleep(max(0, start + index * args.interval - time.monotonic()))
                now = int(time.time())
            else:
                now = args.simulate_start + index * args.interval
            tick(args.db, args.queue, args.interval, now)
    except (OSError, ValueError, sqlite3.Error) as error:
        print("Stopped without dispatch: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

