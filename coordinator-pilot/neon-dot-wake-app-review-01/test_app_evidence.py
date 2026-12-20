"""Exact offline CLI, no App, token, network, or POST."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

EXPECTED = dict(app_id=10,app_slug="review-fixture",installation_id=20,bot_actor_id=30,repository_id=40,owner_id=50)
GOOD = dict(registration=dict(app_id=10,private=True,webhook_active=False),
            app=dict(id=10,slug="review-fixture",owner_id=50,owner_login="yulikkosik"),
            installation=dict(id=20,app_id=10,app_slug="review-fixture",account_id=50,account_login="yulikkosik",
                              repository_selection="selected",suspended_at=None,
                              permissions={"metadata":"read","pull_requests":"write"},events=[]),
            inventory=dict(installation_id=20,full_installation_scope=True,complete=True,total_count=1,
                           repositories=[dict(id=40,full_name="yulikkosik/economic-rf-2")]),
            bot=dict(id=30,login="review-fixture[bot]",type="Bot"))
cases=[("exact independent binding",GOOD,EXPECTED,None)]
for area,key,value,reason in (
    ("registration","private",False,"registration_not_private_or_inactive"),
    ("registration","webhook_active",True,"registration_not_private_or_inactive"),
    ("app","id",11,"app_owner_or_identity_mismatch"),
    ("app","owner_id",51,"app_owner_or_identity_mismatch"),
    ("installation","id",21,"installation_identity_mismatch"),
    ("installation","app_id",11,"installation_identity_mismatch"),
    ("installation","repository_selection","all","installation_scope_mismatch"),
    ("installation","suspended_at","2026-12-20","installation_scope_mismatch"),
    ("installation","permissions",dict(GOOD["installation"]["permissions"],issues="write"),"installation_scope_mismatch"),
    ("installation","events",["issue_comment"],"installation_scope_mismatch"),
    ("inventory","installation_id",21,"repository_inventory_hold"),
    ("inventory","full_installation_scope",False,"repository_inventory_hold"),
    ("inventory","complete",False,"repository_inventory_hold"),
    ("inventory","total_count",2,"repository_inventory_hold"),
    ("inventory","repositories",[{"id":40,"full_name":"other/repo"}],"repository_identity_mismatch"),
    ("bot","id",31,"bot_identity_mismatch"),
    ("bot","login","unrelated[bot]","bot_identity_mismatch"),
    ("bot","type","User","bot_identity_mismatch"),
):
    q=copy.deepcopy(GOOD)
    q[area][key]=value
    cases.append((area+"."+key,q,EXPECTED,reason))
cases.extend([
    ("missing trusted ID", GOOD, dict(EXPECTED,bot_actor_id=None), "expected_identity_missing"),
    ("duplicate evidence key", '{"bot":null,'+json.dumps(GOOD)[1:], EXPECTED, "malformed_evidence")
])
with tempfile.TemporaryDirectory() as tmp:
    conf=Path(tmp)/"expected.json"
    for name, observed, expected, why in cases:
        conf.write_text(json.dumps(expected),encoding="utf-8")
        p=subprocess.run([sys.executable,"-I","-B",str(Path(__file__).with_name("verify_app_evidence.py")),
                          "--expected",str(conf)],text=True,capture_output=True,timeout=5,
                         input=observed if isinstance(observed,str) else json.dumps(observed))
        result={"runtime_verified":False,"sent":False,"launch_authorized":False}
        result.update(result="offline_app_evidence_consistent" if why is None else "hold")
        if why is not None: result["reason"]=why
        assert p.returncode==(0 if why is None else 2) and not p.stderr and json.loads(p.stdout)==result, name
        print("PASS",name)
print(f"PASS {len(cases)} offline CLI paths; no real GitHub App or login asserted")
