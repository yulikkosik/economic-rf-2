from copy import deepcopy
import pathlib, sqlite3, tempfile
from reconciliation import SCHEMA,FIELDS,step

key="1"*32
base=dict(claim_id=key,generation=1,owner="worker-a",lease_id="lease-a",invocation_id="inv-a",
          revision="a"*40,lease_until_ms=500,version=1,phase="claimed",comment_id=None)
pin=dict(task_id="DOT-FIXTURE-01",generation=1,revision="a"*40,claim_id=key,bot_id=123,installation_id=456)
W=("writer","worker-a")
R=("observer","fixture-recovery")
comment=dict(repository="yulikkosik/economic-rf-2",pr=63,comment_id=42,body="DOT-WAKE DOT-FIXTURE-01",author_id=123)
side=dict(pin,comment_id=42,independently_verified=True)
def env(mode="post_response",status=201,invocation="inv-a",**fields):
    observed=dict(expected=pin,evidence=dict(dict(mode=mode,http_status=status,complete=True,
                  comments=[comment],correlations=[side]),**fields))
    return dict(invocation_id=invocation,observation=observed)
with tempfile.TemporaryDirectory() as tmp:
    dbpath=pathlib.Path(tmp)/"case.sqlite"
    db=sqlite3.connect(dbpath)
    db.execute(SCHEMA)
    def row():
        return dict(zip(FIELDS,db.execute("SELECT "+",".join(FIELDS)+" FROM claims").fetchone(),strict=True))
    def reset():
        db.execute("DELETE FROM claims")
        db.execute("INSERT INTO claims VALUES (?,?,?,?,?,?,?,?,?,?)",tuple(base[k] for k in FIELDS))
        db.commit()
    def check(label, expected, principal, now, action, outcome, state, answer=None, pin_=pin):
        before=row()
        assert step(db,expected,principal,now,action,pin_,answer)==outcome,label
        after=row()
        assert after["phase"]==state,label
        if after==before: assert after["version"]==before["version"]
        else: assert after["version"]==before["version"]+1
        db.commit()
        print("PASS",label)
    reset()
    check("crash before arm cannot imply send",row(),R,100,"park","crash_before_arm_no_change","claimed")
    stale=row()
    check("owner arms exact currently leased occurrence",row(),W,101,"arm","armed_fixture_only","in_flight")
    check("same version cannot be armed a second time",stale,W,102,"arm","cas_refused_stale_snapshot","in_flight")
    check("different worker cannot consume receipt",row(),("writer","other"),103,"post_result","lease_or_writer_denied","in_flight",env())
    check("expired lease cannot consume a delayed POST reply",row(),W,500,"post_result","lease_or_writer_denied","in_flight",env())
    check("wrong invocation cannot settle original claim",row(),W,104,"post_result","wrong_invocation","in_flight",env(invocation="inv-b"))
    check("crash after arm exposure parks even before receipt arrives",row(),R,600,"park","parked_unknown_fixture","outcome_unknown")
    check("stale callback after park cannot set sent",dict(row(),phase="in_flight",version=2),W,110,
          "post_result","cas_refused_stale_snapshot","outcome_unknown",env())
    check("incomplete lookup cannot release unknown",row(),R,601,"reconcile","truncated_lookup_hold","outcome_unknown",
          env("get_reconciliation",200,complete=False,comments=[]))
    check("exact independent reconciler resolves once",row(),R,602,"reconcile","reconciled_sent_fixture","sent",env("get_reconciliation",200))
    check("replayed result is read-only",row(),R,603,"reconcile","already_sent_noop","sent",env("get_reconciliation",200))
    assert row()["comment_id"]==42
    with sqlite3.connect(dbpath) as other:
        assert other.execute("SELECT phase,comment_id,count(*) FROM claims").fetchone()==("sent",42,1)
    reset()
    check("bumped approved generation does not transfer claim",row(),W,100,"arm","wrong_approval_binding","claimed",
          pin_=dict(pin,generation=2))
    check("fresh lease can arm a separate fixture",row(),W,100,"arm","armed_fixture_only","in_flight")
    check("GET response cannot enter the POST settlement path",row(),W,101,"post_result","wrong_response_mode","in_flight",env("get_reconciliation",200))
    check("exact POST response settles through one CAS",row(),W,102,"post_result","accepted_sent_fixture","sent",env())
    reset()
    exact=row()
    db.execute("UPDATE claims SET owner='worker-b',lease_id='lease-b',version=2")
    db.commit()
    check("stale owner and lease version cannot arm after replacement",exact,W,101,"arm","cas_refused_stale_snapshot","claimed")
print("16/16 new SQLite transition checks; no send, live quota, authority or DB attestation")
