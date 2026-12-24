"""Deterministic source-only tests. All adapter outcomes below are fixtures,
not Neon/agent/provider evidence or actual effect permission."""
import hashlib
import json
import tempfile
import threading
import unittest
from pathlib import Path
from engine import AGENTS, SELF, Registry, Store, Engine, DIAG_FIELDS, digest, validate_plan

ROOT=Path(__file__).resolve().parent
MANIFEST=json.loads((ROOT/"rules-manifest.json").read_text())
SHA=hashlib.sha256((ROOT/"rules.txt").read_bytes()).hexdigest()
VERSION=MANIFEST["version"]
SLOT=1800000300

def task(ident="repair",executor="Дот2",alternatives=None,deps=None):
    return {"id":ident,"action":"bounded_fixture_repair","scope":"fixture:"+ident,
            "instructions":"repair fixture","executor":executor,"alternatives":alternatives or [],
            "dependencies":deps or [],"expected_result":"correct fixture","verification":"independent fixture proof"}

class Fixture:
    def __init__(self):
        self.health="STOPPED"
        self.unavailable=set()
        self.no_quota=set()
        self.observed=[]
        self.sent=[]
        self.lookups=[]
        self.unknown=set()
        self.denied=set()
        self.lookup_overrides={}
        self.no_effect_agents=set()
        self.proposal=[task()]
        self.conflict=False
        self.fake_verify=False
        self.safe=None
        self._lock=threading.Lock()
    def observe(self,slot,now):
        with self._lock: self.observed.append(slot)
        return {"status":self.health,"ref":"fixture-health-"+str(slot),"observed_at":now}
    def verify(self,kind,evidence):
        return not evidence.get("fake",False)
    def capacity(self,agent,kind,now):
        return {"agent":agent,"available":agent not in self.unavailable,"included":agent not in self.no_quota,
                "ref":"fixture-capacity-"+agent}
    def authorize(self,op):
        return op["kind"] not in self.denied
    def safe_procedures(self,d):
        if self.safe:
            return {"tasks":self.safe,"ref":"fixture-policy"}
        raise ValueError("no configured self repair")
    def outcome(self,op,status="DONE",data=None):
        return {"operation_id":op["id"],"status":status,"ref":"fixture-"+op["id"],"data":data or {}}
    def perform(self,op):
        with self._lock: self.sent.append(op)
        kind=op["kind"]
        if kind in self.unknown:
            return self.outcome(op,"ACCEPTED")
        if kind=="DIAGNOSE":
            return self.outcome(op,data={k:{"fixture":True} for k in DIAG_FIELDS})
        if kind=="RECOMMEND":
            plan=self.proposal
            if self.conflict and op["agent"]=="Gemini":
                plan=[task("other")]
            return self.outcome(op,data={"tasks":plan})
        if kind=="RESOLVE":
            return self.outcome(op,data={"tasks":self.proposal,
                "proposal_ids":[p["id"] for p in op["payload"]["proposals"]],"rationale":"fixture comparison"})
        if kind=="PLAN_REVIEW":
            return self.outcome(op,data={"approved":True,"plan_digest":digest(op["payload"]["tasks"]),
                                        "technical_ref":"fixture-plan-review"})
        if kind=="DISPATCH" and op["agent"] in self.no_effect_agents:
            return self.outcome(op,"NO_EFFECT",{"no_effect":True,"no_active":True,"fenced":True})
        if kind=="VERIFY_TASK":
            return self.outcome(op,data={"verified":not self.fake_verify,
                "target_operation_id":op["payload"]["target_operation_id"],"technical_ref":"fixture-task-proof"})
        if kind=="RESTART":
            self.health="HEALTHY"
            return self.outcome(op,data={"restarted":True,"restart_ref":"fixture-restart"})
        if kind=="VERIFY_RECOVERY":
            return self.outcome(op,data={"healthy":True,"restart_op":op["payload"]["restart_op"],
                                        "technical_ref":"fixture-independent-recovery"})
        return self.outcome(op,data={"fixture":True})
    def lookup(self,op):
        with self._lock: self.lookups.append(op["id"])
        return self.lookup_overrides.get(op["id"],self.outcome(op,"PENDING"))

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.rules=self.root/"rules.txt"
        self.rules.write_bytes((ROOT/"rules.txt").read_bytes())
        self.adapter=Fixture()
        self.store=Store(self.root/"state.db")
        self.registry=Registry(self.rules,SHA,VERSION)
        self.engine=Engine(self.store,self.registry,self.adapter)
    def tearDown(self): self.tmp.cleanup()
    def progress(self,now=SLOT+200):
        for _ in range(4): self.engine.advance(now)
    def ops(self,kind):
        return self.store.rows("SELECT * FROM operations WHERE kind=? ORDER BY round,attempt",(kind,))
    def test_01_healthy(self):
        self.adapter.health="HEALTHY"
        self.engine.tick(SLOT)
        self.progress()
        self.assertEqual(len(self.ops("INDEPENDENT_CHECK")),1)
        self.assertEqual(self.ops("INDEPENDENT_CHECK")[0]["status"],"DONE")
        self.assertFalse(self.ops("DISPATCH"))
    def test_02_outage_full_cycle(self):
        self.engine.tick(SLOT)
        self.progress()
        for kind in ("DIAGNOSE","RECOMMEND","PLAN_REVIEW","DISPATCH","VERIFY_TASK","RESTART","VERIFY_RECOVERY"):
            self.assertTrue(self.ops(kind),kind)
        self.assertNotEqual(self.ops("DISPATCH")[0]["agent"],self.ops("VERIFY_TASK")[0]["agent"])
        self.assertEqual(len(self.ops("RESTART")),1)
        self.engine.tick(SLOT+600)
        self.progress(SLOT+800)
        self.assertEqual(self.store.rows("SELECT state FROM incidents")[0]["state"],"RECOVERED")
    def test_03_code_error_no_unsupported_write(self):
        self.adapter.health="ERROR"
        self.adapter.denied.add("DISPATCH")
        self.engine.tick(SLOT)
        self.progress()
        self.assertEqual(self.ops("DISPATCH")[0]["status"],"DENIED")
        self.assertFalse(self.ops("RESTART"))
        self.assertFalse(any(x["kind"]=="DISPATCH" for x in self.adapter.sent))
    def test_04_configuration_error_diagnostics(self):
        self.adapter.health="ERROR"
        self.engine.tick(SLOT)
        self.progress()
        result=json.loads(self.ops("DIAGNOSE")[0]["result"])["data"]
        self.assertTrue(DIAG_FIELDS <= set(result))
    def test_05_silent_agent(self):
        self.adapter.unknown.add("RECOMMEND")
        self.engine.tick(SLOT)
        self.progress()
        self.assertEqual(len(self.ops("RECOMMEND")),6)
        self.engine.tick(SLOT+600)
        self.progress(SLOT+800)
        self.assertEqual(len(self.ops("RECOMMEND")),6)
        self.assertEqual(len(self.adapter.observed),2)
        self.assertFalse(self.ops("RESTART"))
    def test_06_no_ack_6_slots(self):
        self.adapter.unknown.add("DISPATCH")
        self.engine.tick(SLOT)
        self.progress()
        for n in range(1,6):
            self.engine.tick(SLOT+n*600)
            self.progress(SLOT+n*600+200)
        self.assertEqual(len(self.adapter.observed),6)
        self.assertEqual(len([o for o in self.adapter.sent if o["kind"]=="DISPATCH"]),1)
        self.assertGreater(len(self.adapter.lookups),0)
        self.assertFalse(self.ops("RESTART"))
    def test_07_quota_exhaustion(self):
        self.adapter.no_quota=set(AGENTS)
        self.engine.tick(SLOT); self.progress()
        self.assertFalse(any(o["agent"] in AGENTS for o in self.adapter.sent))
        self.engine.tick(SLOT+600)
        self.assertEqual(len(self.adapter.observed),2)
    def test_08_unavailable_and_fenced_reassignment(self):
        self.adapter.proposal=[task(alternatives=["Доті","Gemini"])]
        self.adapter.no_effect_agents={"Дот2"}
        self.adapter.unavailable={"Доті"}
        self.engine.tick(SLOT);self.progress()
        found=self.ops("DISPATCH")
        self.assertEqual(len(found),2)
        self.assertEqual(found[0]["status"],"NO_EFFECT")
        self.assertEqual(found[1]["agent"],"Gemini")
    def test_09_duplicate_slot_concurrent(self):
        ts=[threading.Thread(target=self.engine.tick,args=(SLOT,)) for _ in range(8)]
        for t in ts:t.start()
        for t in ts:t.join()
        self.assertEqual(self.adapter.observed,[SLOT])
        self.progress()
        self.assertEqual(len(self.ops("DISPATCH")),1)
    def test_10_reboot_reconcile_only(self):
        self.adapter.unknown.add("DISPATCH")
        self.engine.tick(SLOT); self.progress()
        self.engine=Engine(Store(self.root/"state.db"),self.registry,self.adapter)
        self.engine.tick(SLOT+600); self.progress(SLOT+800)
        self.assertEqual(len([o for o in self.adapter.sent if o["kind"]=="DISPATCH"]),1)
        self.assertGreater(len(self.adapter.lookups),0)
    def test_11_interrupted_task_no_false_restart(self):
        self.adapter.fake_verify=True
        self.engine.tick(SLOT);self.progress()
        self.assertEqual(self.ops("DISPATCH")[0]["status"],"DONE")
        self.assertFalse(self.ops("RESTART"))
    def test_12_authorization_denial(self):
        self.adapter.denied.add("RESTART")
        self.engine.tick(SLOT);self.progress()
        self.assertEqual(self.ops("RESTART")[0]["status"],"DENIED")
        self.assertFalse(self.ops("VERIFY_RECOVERY"))
    def test_13_conflicts_reviewed(self):
        self.adapter.conflict=True
        self.engine.tick(SLOT);self.progress()
        self.assertEqual(len(self.ops("RESOLVE")),1)
        self.assertTrue(self.ops("PLAN_REVIEW"))
        self.assertTrue(self.ops("DISPATCH"))
    def test_14_tampered_rules_readonly_health(self):
        self.rules.write_text("stale",encoding="utf-8")
        ans=self.engine.tick(SLOT)
        self.assertEqual(ans["rule_status"],"HOLD_RULES")
        self.progress()
        self.assertEqual(self.adapter.observed,[SLOT])
        self.assertFalse(self.adapter.sent)
    def test_15_safe_self_procedure_without_advice(self):
        self.adapter.safe=[task(executor=SELF)]
        self.adapter.no_quota=set(AGENTS)
        self.engine.tick(SLOT);self.progress()
        self.assertEqual(self.ops("SELF_REPAIR")[0]["status"],"DONE")
        self.assertFalse(self.ops("RESTART"))
    def test_16_dependencies_valid(self):
        self.adapter.proposal=[task("a"),task("b",executor="Доті",deps=["a"])]
        self.engine.tick(SLOT);self.progress()
        sent=[o for o in self.adapter.sent if o["kind"] in ("DISPATCH","VERIFY_TASK")]
        a=next(i for i,o in enumerate(sent) if o["kind"]=="VERIFY_TASK" and o["logical"]=="a")
        b=next(i for i,o in enumerate(sent) if o["kind"]=="DISPATCH" and o["logical"]=="b")
        self.assertLess(a,b)
    def test_17_invalid_proposal(self):
        self.adapter.proposal=[task("a",deps=["b"]),task("b",deps=["a"])]
        self.engine.tick(SLOT); self.progress()
        self.assertFalse(self.ops("DISPATCH"))
        self.assertFalse(self.ops("RESTART"))
    def test_18_no_effect_without_fence_never_reassigned(self):
        self.adapter.proposal=[task(alternatives=["Gemini"])]
        self.adapter.unknown.add("DISPATCH")
        self.engine.tick(SLOT);self.progress()
        r=self.ops("DISPATCH")[0]
        self.adapter.lookup_overrides[r["id"]]={"operation_id":r["id"],"status":"NO_EFFECT","ref":"fixture",
            "data":{"no_effect":True,"no_active":True}}
        self.engine.tick(SLOT+600);self.progress(SLOT+800)
        self.assertEqual(len(self.ops("DISPATCH")),1)
        self.assertEqual(self.ops("DISPATCH")[0]["status"],"UNKNOWN")

if __name__=="__main__": unittest.main(verbosity=2)
