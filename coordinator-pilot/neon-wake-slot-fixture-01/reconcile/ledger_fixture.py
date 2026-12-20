"""SQLite-only prototype of a durable claim. Not a deployed DB adapter or sender."""
from contextlib import closing
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS engie_slot (
  trigger_id TEXT NOT NULL, utc_slot TEXT NOT NULL,
  invocation_id TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('claimed','sent','unknown')),
  comment_id INTEGER UNIQUE CHECK(comment_id IS NULL OR comment_id>0),
  PRIMARY KEY(trigger_id, utc_slot),
  UNIQUE(trigger_id, invocation_id),
  CHECK ((state='sent') = (comment_id IS NOT NULL))
);
"""

def open_db(path):
    return sqlite3.connect(path, timeout=5, isolation_level=None)

def claim(path, trigger_id, utc_slot, invocation_id, verified_occurrence, capacity):
    if verified_occurrence is not True:
        return "unverified"
    if capacity != "allowed":
        return "capacity_hold"
    with closing(open_db(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        matches=db.execute(
            "SELECT utc_slot,invocation_id,state FROM engie_slot "
            "WHERE trigger_id=? AND (utc_slot=? OR invocation_id=?)",
            (trigger_id, utc_slot, invocation_id)).fetchall()
        if matches:
            db.rollback()
            if len(matches)!=1 or matches[0][:2] != (utc_slot,invocation_id):
                return "registry_conflict"
            return {"sent":"duplicate","unknown":"unknown_hold","claimed":"already_claimed"}[matches[0][2]]
        db.execute("INSERT INTO engie_slot VALUES (?,?,?,'claimed',NULL)", (trigger_id,utc_slot,invocation_id))
        db.commit()
        return "recorded_fixture_only"
