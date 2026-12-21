#!/usr/bin/env python3
"""Same-host, synthetic-only reservation and backup proof. No service or network."""
import hashlib, json, sqlite3, sys
from contextlib import closing
from pathlib import Path

ROOT=Path(__file__).resolve().parent
ROLES={"doti","engie"}
TASK="SYNTHETIC-CORE62-LOCAL-FIRST"
DOLLAR="accepted-fixture-only"
PRIMARY=ROOT/"pilot.sqlite"
RESTORED=ROOT/"restored.sqlite"

def encode(o):
    return json.dumps(o,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
def connect(path):
    db=sqlite3.connect(path, timeout=4, isolation_level=None)
    db.execute("PRAGMA busy_timeout=4000")
    db.execute("PRAGMA foreign_keys=ON")
    return db
def schema(db):
    db.executescript(
        "CREATE TABLE task(id TEXT PRIMARY KEY,owner TEXT CHECK(owner in ('doti','engie')),revision INTEGER CHECK(revision IN(1,2)),result TEXT);"
        "CREATE TABLE journal(sequence INTEGER PRIMARY KEY,task_id TEXT NOT NULL REFERENCES task(id),owner TEXT NOT NULL CHECK(owner IN('doti','engie')),event TEXT NOT NULL CHECK(event IN('claim','complete')),UNIQUE(task_id,event));"
    )
def open_new(path):
    with path.open("xb"):
        pass
    return connect(path)
def restore(data):
    data=validate(data)
    db=open_new(RESTORED)
    with closing(db):
        schema(db)
        db.execute("BEGIN IMMEDIATE")
        db.executemany("INSERT INTO task VALUES (?,?,?,?)",data["tasks"])
        db.executemany("INSERT INTO journal VALUES (?,?,?,?)",data["journal"])
        db.commit()

def apply(action,role,expected):
    if role not in ROLES:
        return False
    with closing(connect(PRIMARY)) as db:
        db.execute("BEGIN IMMEDIATE")
        previous=db.execute("SELECT owner,revision,result FROM task WHERE id=?",(TASK,)).fetchone()
        if action=="claim" and expected==0 and previous is None:
            db.execute("INSERT INTO task VALUES (?,?,1,NULL)",(TASK,role))
        elif action=="complete" and expected==1 and previous==(role,1,None):
            db.execute("UPDATE task SET revision=2,result=? WHERE id=? AND owner=? AND revision=1",(DOLLAR,TASK,role))
        else:
            db.rollback()
            return False
        db.execute("INSERT INTO journal(task_id,owner,event) VALUES (?,?,?)",(TASK,role,action))
        db.commit()
        return True

def snapshot(path):
    with closing(connect(path)) as db:
        db.execute("BEGIN")
        tasks=[list(r) for r in db.execute("SELECT id,owner,revision,result FROM task ORDER BY id")]
        journal=[list(r) for r in db.execute("SELECT sequence,task_id,owner,event FROM journal ORDER BY sequence")]
        db.commit()
    payload={"format":"local-first-backup/v1","scope":"synthetic_only","tasks":tasks,"journal":journal}
    return {"sha256":hashlib.sha256(encode(payload)).hexdigest(),"body":payload}

def validate(obj):
    assert type(obj) is dict and set(obj)=={"sha256","body"}
    p=obj["body"]
    assert set(p)=={"format","scope","tasks","journal"}
    assert obj["sha256"]==hashlib.sha256(encode(p)).hexdigest()
    assert p["format"]=="local-first-backup/v1" and p["scope"]=="synthetic_only"
    assert len(p["tasks"])==1
    i, owner, revision, result=p["tasks"][0]
    assert (i,revision,result)==(TASK,2,DOLLAR) and type(revision) is int and owner in ROLES
    assert p["journal"]==[[1,TASK,owner,"claim"],[2,TASK,owner,"complete"]]
    return p

def main(argv):
    if argv==["init"]:
        with closing(open_new(PRIMARY)) as db:
            schema(db)
    elif len(argv)==3 and argv[0] in {"claim","complete"}:
        if not apply(argv[0],argv[1],int(argv[2])): return 3
    elif argv==["snapshot"]:
        s=snapshot(PRIMARY)
        validate(s)
        print(encode(s).decode())
    elif argv==["restore"]:
        source=sys.stdin.buffer.read(4097)
        if len(source)>4096: return 2
        restore(json.loads(source))
    elif argv==["verify-restored"]:
        s=snapshot(RESTORED)
        validate(s)
        print(encode(s).decode())
    else:
        return 2
    return 0

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("refusing to run with disabled checks")
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (AssertionError, OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        print("local backup pilot: input rejected",file=sys.stderr)
        raise SystemExit(2)
