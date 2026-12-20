"""Offline only: atomically consume synthetic admission and claim exact slot."""
from contextlib import closing
from ledger_fixture import open_db

BUDGET_SCHEMA = """
CREATE TABLE budget (
 policy TEXT, lane TEXT, window_id TEXT, cap INTEGER NOT NULL CHECK(cap>=0),
 used INTEGER NOT NULL DEFAULT 0 CHECK(used>=0 AND used<=cap),
 expires_ms INTEGER NOT NULL, PRIMARY KEY(policy,lane,window_id)
);
CREATE TABLE reservation (
 trigger_id TEXT, utc_slot TEXT, invocation_id TEXT NOT NULL,
 policy TEXT NOT NULL, lane TEXT NOT NULL, window_id TEXT NOT NULL,
 PRIMARY KEY(trigger_id,utc_slot), UNIQUE(trigger_id,invocation_id)
);
"""

def reserve(path, *, policy, lane, window_id, trigger_id, utc_slot, invocation_id, now_ms):
    # The ledger rows and now are fixture inputs; this is not a quota oracle.
    if lane!="ENGIE-WAKE":
        return "scope_hold"
    with closing(open_db(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        matches=db.execute("""SELECT utc_slot,invocation_id FROM reservation
            WHERE trigger_id=? AND (utc_slot=? OR invocation_id=?)""",
            (trigger_id,utc_slot,invocation_id)).fetchall()
        if matches:
            db.rollback()
            return "already_reserved" if matches==[(utc_slot,invocation_id)] else "conflict"
        updated=db.execute("""UPDATE budget SET used=used+1
            WHERE policy=? AND lane=? AND window_id=? AND expires_ms>? AND used<cap""",
            (policy,lane,window_id,now_ms)).rowcount
        if updated!=1:
            db.rollback()
            return "capacity_hold"
        db.execute("INSERT INTO reservation VALUES(?,?,?,?,?,?)",
                   (trigger_id,utc_slot,invocation_id,policy,lane,window_id))
        db.commit()
        return "reserved_shadow_only"
