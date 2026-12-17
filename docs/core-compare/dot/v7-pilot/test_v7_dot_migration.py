import copy
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core import (Coordinator, DispatchAmbiguous, DispatchNeedsReconciliation,
                  InvalidState, LocalFileBackend, ReservationConflict, ReviewRejected,
                  migrate_v7_for_dot_pilot, validate_v7)

FIXTURE=Path(__file__).resolve().parents[1]/"docs/chat-history/reservations-v7.json"
SCOPE="docs/engie-exec/dot-v7-pilot"
PLAN="DOT-V7-TEST-1"

class DotMigration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.legacy=json.loads(FIXTURE.read_bytes())

    def backend(self, doc):
        f=self.root/"fixture.json"
        f.write_text(json.dumps(doc))
        return LocalFileBackend.from_fixture(f,self.root/"state.json")

    def reserve(self,c,plan=PLAN):
        return c.reserve("dot",plan,SCOPE,["One read-only test"],source="manual",
                         started_at="2026-12-18")

    def test_legacy_read_and_migration_preserve_plans_and_history(self):
        before=copy.deepcopy(self.legacy)
        validate_v7(self.legacy)
        got=migrate_v7_for_dot_pilot(self.legacy)
        self.assertEqual(migrate_v7_for_dot_pilot(got),got)
        self.assertIsNone(got["plans"].pop("dot"))
        got["participant_policy"]["active"].remove("dot")
        self.assertEqual(got,before)
        self.assertEqual(self.legacy,before)

    def test_slot_alone_and_arbitrary_slots_do_not_grant_permission(self):
        v=copy.deepcopy(self.legacy)
        v["plans"]["dot"]=None
        validate_v7(v)
        with self.assertRaises(ReservationConflict):
            self.reserve(Coordinator(self.backend(v)))
        with self.assertRaises(ReservationConflict):
            migrate_v7_for_dot_pilot(v)
        v["plans"]["other"]=None
        with self.assertRaises(InvalidState):
            validate_v7(v)

    def test_existing_explicit_deny_survives_migration(self):
        self.legacy["participant_policy"]["excluded"].append("dot")
        before=copy.deepcopy(self.legacy)
        with self.assertRaises(ReservationConflict):
            migrate_v7_for_dot_pilot(self.legacy)
        self.assertEqual(before,self.legacy)

    def test_concurrent_reservations_one_winner(self):
        b=self.backend(migrate_v7_for_dot_pilot(self.legacy))
        barrier=threading.Barrier(2)
        def attempt(n):
            c=Coordinator(LocalFileBackend(b.path))
            barrier.wait(timeout=4)
            try:
                self.reserve(c,f"DOT-V7-{n}")
            except ReservationConflict:
                return False
            return True
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(attempt,range(2))),1)

    def test_repeat_after_lost_receipt_never_creates_second_effect(self):
        b=self.backend(migrate_v7_for_dot_pilot(self.legacy))
        c=Coordinator(b)
        self.reserve(c)
        calls=[]
        def effect(intent):
            calls.append(intent)
            raise TimeoutError("simulated lost response")
        with self.assertRaises(DispatchAmbiguous) as error:
            c.dispatch_once(PLAN,effect)
        c=Coordinator(LocalFileBackend(b.path))
        with self.assertRaises(DispatchNeedsReconciliation):
            c.dispatch_once(PLAN,effect)
        intent=error.exception.intent_id
        self.assertEqual(calls,[intent])
        self.assertEqual(c.reconcile(intent,"found",run_ref="local://read-only"),"dispatched")

    def test_research_does_not_pass_without_independent_review(self):
        import hashlib
        b=self.backend(migrate_v7_for_dot_pilot(self.legacy))
        c=Coordinator(b)
        self.reserve(c)
        intent,ref=c.dispatch_once(PLAN,lambda _: "local://read-only")
        fence=c.acquire_lease(PLAN,"dot-audit",10)
        payload=b"sample artifact"
        proof=b"sample review"
        sha=lambda data:hashlib.sha256(data).hexdigest()
        with self.assertRaises(ReviewRejected):
            c.accept_result(PLAN,"dot-audit",fence,ref,author="dot",reviewer="dot",
                author_identity="dot",reviewer_identity="dot",intent_id=intent,
                content_sha256=sha(payload),review_evidence_ref="local://review",
                review_evidence_sha256=sha(proof),artifact_bytes=payload,
                review_evidence_bytes=proof)
        self.assertNotIn(PLAN,b.load().value["results"])
