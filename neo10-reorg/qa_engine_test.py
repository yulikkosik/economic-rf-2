"""Independent adversarial fixture tests for the Neo10 source candidate.

All providers are in-memory test doubles. No connection to deployed Neon, AI agents,
GitHub or shared memory is attempted. Results are source-level only.
"""
import hashlib
import json
import re
import shutil
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from engine import AGENTS, SELF, Engine, Registry, Store, digest, op_view

ROOT = Path(__file__).resolve().parent
VERSION = "NEO10-RULES-20261224-2341-R01"
SHA = "810667eec9404d2a4383658fa8b12c41677c90c37d186e21e7ba09d2dd4f1cef"
SLOT = 1_800_000_300
DEFINITION = {
    "id": "fix-one", "action": "repair-allowed-scope", "scope": "fixture-only",
    "instructions": "fixture procedure, not a live command", "executor": "Дот2",
    "alternatives": ["Copilot"], "dependencies": [],
    "expected_result": "fixture repair proof", "verification": "independent fixture observation",
}


class QAAdapter:
    """Deliberately bounded fixture adapter; no real effect or trustworthy live evidence."""
    def __init__(self):
        self.health = "STOPPED"
        self.health_slots = {}
        self.observed = []
        self.performed = []
        self.looked_up = []
        self.restrict_agents = set()
        self.restrict_kinds = set()
        self.deny_kind = set()
        self.custom = {}
        self.lookup_custom = {}
        self.plan = [dict(DEFINITION)]
        self.lock = threading.Lock()

    def observe(self, slot, now):
        with self.lock:
            self.observed.append(slot)
        health = self.health_slots.get(slot, self.health)
        if health == "RAISE":
            raise RuntimeError("fixture health read failed")
        return {"status": health, "ref": "qa-health-" + str(slot),
                "observed_at": now, "fixture_verified": True}

    def verify(self, kind, evidence):
        return evidence.get("fixture_verified") is True

    def capacity(self, agent, kind, now):
        return {"agent": agent, "available": agent not in self.restrict_agents
                and kind not in self.restrict_kinds, "included": True,
                "ref": "qa-capacity:" + agent + ":" + kind, "fixture_verified": True}

    def authorize(self, op):
        return op["kind"] not in self.deny_kind

    def safe_procedures(self, diagnostics):
        return {"fixture_verified": False}

    def answer(self, op, status="DONE", data=None, verified=True):
        return {"operation_id": op["id"], "status": status, "ref": "qa-outcome:" + op["id"],
                "data": data or {}, "fixture_verified": verified}

    def perform(self, op):
        with self.lock:
            self.performed.append((op["kind"], op["id"], op["agent"], op["payload"]))
        if op["kind"] in self.custom:
            return self.custom[op["kind"]](op)
        k = op["kind"]
        if k == "DIAGNOSE":
            return self.answer(op, data={
                "journals": "fixture logs", "errors": "fixture fault", "processes": "stopped",
                "last_successful": "fixture previous successful", "configuration": "fixture config",
                "resources": "fixture included capacity"
            })
        if k == "RECOMMEND":
            return self.answer(op, data={"tasks": self.plan})
        if k == "PLAN_REVIEW":
            return self.answer(op, data={"approved": True, "plan_digest": digest(op["payload"]["tasks"]),
                                          "technical_ref": "qa-plan-proof"})
        if k == "VERIFY_TASK":
            return self.answer(op, data={"verified": True,
                                          "target_operation_id": op["payload"]["target_operation_id"],
                                          "technical_ref": "qa-independent-result-proof"})
        if k == "RESTART":
            return self.answer(op, data={"restarted": True, "restart_ref": "qa-restarted"})
        if k == "VERIFY_RECOVERY":
            return self.answer(op, data={"healthy": True, "restart_op": op["payload"]["restart_op"],
                                          "technical_ref": "qa-new-health"})
        return self.answer(op, data={"fixture": "completed"})

    def lookup(self, op):
        with self.lock:
            self.looked_up.append((op["kind"], op["id"]))
        if op["kind"] in self.lookup_custom:
            return self.lookup_custom[op["kind"]](op)
        return self.answer(op, status="PENDING")

    def calls(self, kind):
        return [c for c in self.performed if c[0] == kind]


class IndependentEngineQA(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="neo10-qa-")
        self.path = Path(self.temp.name)
        self.rules = self.path / "rules.txt"
        shutil.copyfile(ROOT / "rules.txt", self.rules)
        self.db = self.path / "state.sqlite"
        self.reg = Registry(self.rules, SHA, VERSION)
        self.store = Store(self.db)
        self.a = QAAdapter()
        self.e = Engine(self.store, self.reg, self.a)

    def tearDown(self):
        self.temp.cleanup()

    def advance(self, when):
        self.e.advance(when, max_ops=100)

    def start_and_advance(self):
        self.e.tick(SLOT)
        self.advance(SLOT + 200)

    def rows(self, table, where="", args=()):
        return self.store.rows("SELECT * FROM "+table+(" WHERE "+where if where else ""), args)

    def test_six_slots_missing_ack_and_provider_quota(self):
        self.a.custom["INDEPENDENT_CHECK"] = lambda op: self.a.answer(op, "PENDING")
        self.a.restrict_kinds.update({"RECOMMEND", "RESOLVE", "PLAN_REVIEW", "DISPATCH"})
        for i in range(6):
            slot = SLOT + 600*i
            self.e.tick(slot)
            self.advance(slot + 200)
        self.assertEqual(self.a.observed, [SLOT+600*i for i in range(6)])
        self.assertEqual(len(self.rows("cycles")), 6)
        self.assertGreaterEqual(len(self.rows("operations", "status='PENDING'")), 1)
        self.assertFalse(self.a.calls("DISPATCH"))
        self.assertFalse(self.a.calls("RESTART"))

    def test_concurrent_duplicate_slot_one_probe(self):
        self.a.health = "HEALTHY"
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.e.tick(SLOT), range(8)))
        self.assertEqual(len(self.rows("cycles")), 1)
        self.assertEqual(len(self.a.observed), 1)
        self.assertEqual(sum(x.get("duplicate", False) for x in results), 7)

    def test_crash_unknown_dispatch_reopen_never_replays(self):
        def lose_result(op):
            raise TimeoutError("fixture: effect outcome unknown")
        self.a.custom["DISPATCH"] = lose_result
        self.start_and_advance()
        self.assertEqual(len(self.a.calls("DISPATCH")), 1)
        op_id = self.a.calls("DISPATCH")[0][1]
        op = self.rows("operations", "id=?", (op_id,))[0]
        self.assertEqual(op["status"], "UNKNOWN")
        # New engine/store objects simulate reopening same durable database.
        self.store = Store(self.db)
        self.e = Engine(self.store, self.reg, self.a)
        for i in range(1, 4):
            self.e.tick(SLOT+600*i)
            self.advance(SLOT+600*i+200)
        self.assertEqual(len(self.a.calls("DISPATCH")), 1)
        self.assertIn(("DISPATCH", op_id), self.a.looked_up)
        self.assertEqual(len(self.rows("cycles")), 4)
        self.assertFalse(self.a.calls("RESTART"))

    def test_tampered_registry_health_monitor_but_no_effects(self):
        self.rules.write_bytes(self.rules.read_bytes() + b"\nTAMPER")
        out = self.e.tick(SLOT)
        self.assertEqual(out["rule_status"], "HOLD_RULES")
        self.assertEqual(self.a.observed, [SLOT])
        self.assertEqual(self.e.advance(SLOT+200)["rule_status"], "HOLD_RULES")
        self.assertEqual(self.a.performed, [])
        self.assertEqual(len(self.rows("operations")), 0)

    def test_failure_in_observe_does_not_poison_future_slot(self):
        self.a.health_slots[SLOT] = "RAISE"
        self.a.health_slots[SLOT+600] = "HEALTHY"
        first = self.e.tick(SLOT)
        second = self.e.tick(SLOT+600)
        self.assertEqual(first["evidence"]["status"], "UNKNOWN")
        self.assertEqual(second["evidence"]["status"], "HEALTHY")

    def test_exact_owner_prompt_in_advice(self):
        self.start_and_advance()
        text = self.rules.read_text(encoding="utf-8")
        exact = re.search("«([^»]+)»", text).group(1)
        calls = self.a.calls("RECOMMEND")
        self.assertEqual({x[2] for x in calls}, set(AGENTS))
        self.assertTrue(all(x[3]["prompt"] == exact for x in calls))

    def test_wrong_independent_proof_cannot_restart(self):
        self.a.custom["VERIFY_TASK"] = lambda op: self.a.answer(
            op, data={"verified": True, "target_operation_id": "wrong-operation",
                      "technical_ref": "qa-false-proof"})
        self.start_and_advance()
        self.assertEqual(len(self.a.calls("DISPATCH")), 1)
        self.assertEqual(len(self.a.calls("VERIFY_TASK")), 1)
        self.assertFalse(self.a.calls("RESTART"))

    def test_quota_unavailable_does_not_invoke_ai(self):
        self.a.restrict_agents.update(AGENTS)
        self.start_and_advance()
        self.assertEqual({x[2] for x in self.a.performed}, {SELF})
        self.assertFalse(self.a.calls("RECOMMEND"))
        self.assertFalse(self.a.calls("RESTART"))

    def test_authorization_denial_no_fallback_bypass(self):
        self.a.deny_kind.add("DISPATCH")
        self.start_and_advance()
        self.advance(SLOT+400)
        self.assertFalse(self.a.calls("DISPATCH"))
        self.assertTrue(self.rows("operations", "kind='DISPATCH' AND status='DENIED'"))
        self.assertFalse(self.a.calls("RESTART"))

    def test_available_alternative_workers(self):
        original = self.a.capacity
        self.a.capacity = lambda agent,kind,now: (
            {**original(agent,kind,now), "available":False}
            if kind=="DISPATCH" and agent=="Дот2" else original(agent,kind,now))
        self.start_and_advance()
        calls = self.a.calls("DISPATCH")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][2], "Copilot")

    def test_stale_queued_dispatch_must_not_run_on_healthy_state(self):
        self.a.restrict_kinds.add("DISPATCH")
        self.start_and_advance()
        self.assertTrue(self.rows("operations", "kind='DISPATCH' AND status='QUEUED'"))
        self.assertFalse(self.a.calls("DISPATCH"))
        self.a.health = "HEALTHY"
        self.e.tick(SLOT+600)
        self.a.restrict_kinds.remove("DISPATCH")
        self.advance(SLOT+800)
        self.assertFalse(self.a.calls("DISPATCH"), "queued incident task executed after healthy observation")

    def test_complete_fixture_recovery_needs_post_restart_health(self):
        self.start_and_advance()
        self.assertEqual(len(self.a.calls("RESTART")), 1)
        self.assertEqual(self.rows("incidents")[0]["state"], "OPEN")
        self.a.health = "HEALTHY"
        self.e.tick(SLOT+600)
        self.advance(SLOT+800)
        self.assertEqual(self.rows("incidents")[0]["state"], "RECOVERED")
        self.assertEqual(len(self.a.calls("RESTART")), 1)

    def test_conflicting_advice_rejected_without_resolution(self):
        def conflicting(op):
            changed={**DEFINITION, "instructions":op["agent"]}
            return self.a.answer(op, data={"tasks":[changed]})
        self.a.custom["RECOMMEND"] = conflicting
        self.a.restrict_kinds.add("RESOLVE")
        self.start_and_advance()
        self.assertTrue(self.rows("operations", "kind='RESOLVE'"))
        self.assertFalse(self.a.calls("DISPATCH"))

    def test_new_diagnostics_replan_after_independent_rejection(self):
        # First independently rejected proposal is terminal and a fresher diagnosis follows.
        self.a.custom["PLAN_REVIEW"] = lambda op: self.a.answer(op, data={
            "approved":False,"plan_digest":digest(op["payload"]["tasks"]),"technical_ref":"qa-no"})
        self.start_and_advance()
        self.assertFalse(self.a.calls("DISPATCH"))
        self.a.custom.pop("PLAN_REVIEW")
        self.a.plan=[{**DEFINITION, "instructions":"fresh plan after rejection"}]
        self.e.tick(SLOT+600)
        self.advance(SLOT+800)
        self.assertGreaterEqual(len(self.a.calls("PLAN_REVIEW")), 2,
                                "new verified diagnostic did not permit replan after rejection")
        self.assertEqual(len(self.a.calls("DISPATCH")), 1)


    def test_old_persisted_pin_does_not_stop_read_only_check(self):
        old = Registry(self.rules, SHA, "NEO10-OBSOLETE-TEST-PIN")
        restarted = Engine(Store(self.db), old, self.a)
        out = restarted.tick(SLOT)
        self.assertEqual(out["rule_status"], "HOLD_RULES")
        self.assertEqual(self.a.observed, [SLOT])
        self.assertEqual(restarted.advance(SLOT + 100)["rule_status"], "HOLD_RULES")
        self.assertEqual(self.a.performed, [])

    def test_unfenced_no_effect_cannot_release_unknown_dispatch(self):
        # A provider declaring no effect without an authenticated fence is not valid
        # proof that a late original dispatch cannot happen.
        self.a.custom["DISPATCH"] = lambda op: self.a.answer(op, "NO_EFFECT",
            {"no_effect":True,"no_active":True})
        self.start_and_advance()
        self.e.tick(SLOT+600)
        self.advance(SLOT+800)
        self.assertEqual(len(self.a.calls("DISPATCH")), 1)
        self.assertFalse(self.a.calls("RESTART"))

    def test_fenced_no_effect_can_reassign_once(self):
        def no_effect_then_alternative(op):
            if op["agent"] == "Дот2":
                return self.a.answer(op,"NO_EFFECT",
                    {"no_effect":True,"no_active":True,"fenced":True})
            return self.a.answer(op,data={"proof":"alternate fixture"})
        self.a.custom["DISPATCH"] = no_effect_then_alternative
        self.start_and_advance()
        calls=self.a.calls("DISPATCH")
        self.assertEqual([c[2] for c in calls], ["Дот2","Copilot"])
        self.assertNotEqual(calls[0][1], calls[1][1])

    def test_pre_send_old_claim_cannot_use_new_claim_generation(self):
        self.a.restrict_kinds.add("DISPATCH")
        self.start_and_advance()
        self.a.restrict_kinds.remove("DISPATCH")
        row=op_view(self.rows("operations","kind='DISPATCH' AND status='QUEUED'")[0])
        old_claim=self.e._claim(row,SLOT+250)
        self.assertTrue(old_claim)
        self.e._reconcile(old_claim,SLOT+400)
        row=op_view(self.rows("operations","id=?",(row["id"],))[0])
        fresh_claim=self.e._claim(row,SLOT+401)
        self.assertTrue(fresh_claim)
        self.e._do(old_claim,SLOT+402)
        self.assertFalse(self.a.calls("DISPATCH"),"expired claimant used the successor's claim")
        self.e._do(fresh_claim,SLOT+402)
        self.assertEqual(len(self.a.calls("DISPATCH")),1)

    def test_self_repair_not_waiting_on_ai_but_restart_needs_review(self):
        self.a.restrict_agents.update(AGENTS)
        self.a.safe_procedures=lambda evidence: {
            "tasks":[{**DEFINITION,"executor":SELF,"alternatives":[]}],
            "fixture_verified":True,
        }
        self.start_and_advance()
        self.assertEqual(len(self.a.calls("SELF_REPAIR")),1)
        self.assertFalse(self.a.calls("RESTART"),"independent verification is unavailable")

    def test_reopened_interrupted_probe_not_falsely_completed(self):
        def crash(slot, now):
            raise KeyboardInterrupt("fixture interrupted after durable PROBE_BEGIN")
        self.a.observe=crash
        with self.assertRaises(KeyboardInterrupt):
            self.e.tick(SLOT)
        self.a=QAAdapter()
        self.store=Store(self.db)
        self.e=Engine(self.store,self.reg,self.a)
        self.e.tick(SLOT+600)
        old=self.rows("cycles","slot=?",(SLOT,))[0]
        self.assertNotEqual(old["status"],"HEALTHY")
        self.assertEqual(len(self.rows("cycles")),2)
        # A prior uncompleted probe must be explicitly distinguishable from an
        # indefinitely active one, so an audit can count its slot as a gap.
        self.assertNotEqual(old["status"],"PROBING", "interrupted probe never reconciled")

    def test_dependency_requires_verified_completion(self):
        second={**DEFINITION,"id":"fix-two","scope":"second-fixture",
                "dependencies":["fix-one"]}
        self.a.plan=[dict(DEFINITION),second]
        self.start_and_advance()
        dispatch=[(i,c) for i,c in enumerate(self.a.performed) if c[0]=="DISPATCH"]
        verify=[(i,c) for i,c in enumerate(self.a.performed) if c[0]=="VERIFY_TASK"]
        self.assertEqual([c[3]["task"]["id"] for _,c in dispatch], ["fix-one","fix-two"])
        self.assertLess(verify[0][0],dispatch[1][0])

    def test_independent_tasks_dispatched_in_parallel(self):
        second={**DEFINITION,"id":"fix-two","scope":"second-fixture",
                "executor":"Copilot","alternatives":["Дот2"]}
        self.a.plan=[dict(DEFINITION),second]
        barrier=threading.Barrier(2)
        def concurrent(op):
            barrier.wait(timeout=2)
            return self.a.answer(op,data={"parallel_fixture":True})
        self.a.custom["DISPATCH"]=concurrent
        self.start_and_advance()
        dispatch=self.rows("operations","kind='DISPATCH'")
        self.assertEqual(len(dispatch),2)
        self.assertTrue(all(x["status"]=="DONE" for x in dispatch),"independent dispatches did not overlap")


if __name__ == "__main__":
    unittest.main(verbosity=2)
