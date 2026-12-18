import json
import unittest
from datetime import datetime, timezone
from gate import EXPECTED_WRITERS, git_blob, review

NOW = datetime(2026, 12, 18, 9, 10, tzinfo=timezone.utc)

class Gate(unittest.TestCase):
    def setUp(self):
        self.raw = json.dumps({"plans":{"android":None,"dot":None}}).encode()
        self.sha = git_blob(self.raw)
        self.evidence = dict(snapshot_blob=self.sha,
                             writers={k:"paused_or_read_only" for k in EXPECTED_WRITERS},
                             start="2026-12-18T09:05:00+00:00",
                             end="2026-12-18T09:15:00+00:00",
                             unresolved_intents=[], native_manual_proof=True,
                             native_schedule_proof=True)
    def result(self):
        return review(self.raw,self.sha,self.evidence,now=NOW)
    def test_even_full_evidence_requires_independent_review(self):
        x=self.result()
        self.assertEqual(x["verdict"],"review_required")
        self.assertFalse(x["authorizes_write"])
    def test_occupied_unknown_or_known_owner_blocks(self):
        self.raw = b'{"plans":{"android":{"id":"ANDROID-0156"},"unknown":{"id":"OTHER"}}}'
        self.assertEqual(self.result()["active_slots"], ["ANDROID-0156","OTHER"])
        self.assertIn("occupied_reservation_slots",self.result()["reasons"])
    def test_snapshot_drift_blocks(self):
        self.sha = "0"*40
        self.assertIn("snapshot_changed_or_unknown",self.result()["reasons"])
    def test_missing_writer_ack_blocks(self):
        self.evidence["writers"].pop("manual_external")
        self.assertIn("writer_inventory_or_acknowledgments_incomplete",self.result()["reasons"])
    def test_expired_window_blocks(self):
        self.evidence["end"] = "2026-12-18T09:09:00+00:00"
        self.assertIn("writer_window_closed_or_too_long",self.result()["reasons"])
    def test_unknown_receipt_blocks(self):
        self.evidence["unresolved_intents"] = ["in_flight"]
        self.assertIn("unresolved_or_unverified_intents",self.result()["reasons"])
    def test_replayed_evidence_for_other_snapshot_blocks(self):
        self.evidence["snapshot_blob"] = "0"*40
        self.assertIn("writer_window_not_bound_to_snapshot",self.result()["reasons"])
    def test_simulated_manual_does_not_count(self):
        self.evidence["native_manual_proof"] = "simulated"
        self.assertIn("native_event_evidence_missing",self.result()["reasons"])

if __name__ == "__main__":
    unittest.main()
