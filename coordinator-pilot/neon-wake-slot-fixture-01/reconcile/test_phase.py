from copy import deepcopy
from phase import transition

p=dict(task_id="DOT-FIXTURE-01",generation=1,revision="a"*40,claim_id="1"*32,bot_id=123,installation_id=456)
comment=dict(repository="yulikkosik/economic-rf-2",pr=63,comment_id=42,body="DOT-WAKE DOT-FIXTURE-01",author_id=123)
side=dict(p,comment_id=42,independently_verified=True)
def ev(mode,status,**fields):
    return dict(expected=p,evidence=dict(dict(mode=mode,http_status=status,complete=True,comments=[comment],correlations=[side]),**fields))
flight=dict(phase="in_flight",comment_id=None)
unknown=dict(phase="outcome_unknown",comment_id=None)
sent=dict(phase="sent",comment_id=42)
post=ev("post_response",201)
get=ev("get_reconciliation",200)
other=deepcopy(get);other["expected"]["generation"]=2
cases=[
 ("exact POST transitions once",flight,post,"accepted_sent_fixture",sent),
 ("timeout parks claim",flight,ev("post_response",0),"hold_unknown_outcome",unknown),
 ("201 without matching receipt also parks",flight,ev("post_response",201,correlations=[]),"hold_unknown_outcome",unknown),
 ("complete negative GET does not authorize retry",unknown,ev("get_reconciliation",200,comments=[]),"complete_absence_hold",unknown),
 ("truncated empty page is not complete absence",unknown,ev("get_reconciliation",200,complete=False,comments=[]),"truncated_lookup_hold",unknown),
 ("overlapping same comment on two pages stays unknown",unknown,ev("get_reconciliation",200,comments=[comment,comment]),"hold_unknown_outcome",unknown),
 ("exact GET resolves an unknown claim",unknown,get,"reconciled_sent_fixture",sent),
 ("replayed positive does not emit second effect",sent,get,"already_sent_noop",sent),
 ("different generation cannot reconcile same marker",unknown,other,"hold_unverified",unknown),
 ("a second POST response cannot reopen the unknown phase",unknown,post,"hold_wrong_phase",unknown),
]
for label,old,observed,status,expected in cases:
    saved=deepcopy(old)
    assert transition(old,p,observed)==(status,expected),label
    assert old==saved
    print("PASS",label)
print("10/10 local synthetic transitions; zero sends, no retry authorization")
