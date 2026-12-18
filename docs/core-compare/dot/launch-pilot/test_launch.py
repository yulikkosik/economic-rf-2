import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from launch import BRANCH, REPO, launch

FIXTURE = Path(os.environ["DOT_TEST_V7"])

def event(name):
    env = dict(GITHUB_REPOSITORY=REPO, GITHUB_REF=BRANCH, GITHUB_EVENT_NAME=name,
               GITHUB_ACTOR="yulikkosik", GITHUB_TRIGGERING_ACTOR="yulikkosik")
    data = {"sender": {"login": "yulikkosik", "id": 368142780, "type": "User"},
            "repository": {"id": 1493642304}, "ref": BRANCH, "deleted": False}
    return env, data

class Launch(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.state = Path(d.name) / "state"

    def run_event(self, name):
        return launch(*event(name), FIXTURE, self.state)

    def test_manual_then_push_one_effect(self):
        self.assertEqual(self.run_event("workflow_dispatch")["value"], 42)
        self.assertEqual(self.run_event("push")["outcome"], "already_reserved_no_new_effect")
        self.assertEqual(json.loads((self.state / "receipt.json").read_text())["event"], "workflow_dispatch")

    def test_push_then_manual_one_effect(self):
        self.assertEqual(self.run_event("push")["value"], 42)
        self.assertEqual(self.run_event("workflow_dispatch")["outcome"], "already_reserved_no_new_effect")
        self.assertEqual(json.loads((self.state / "receipt.json").read_text())["event"], "push")

    def test_concurrent_inputs_one_dispatch(self):
        barrier = threading.Barrier(2)
        def attempt(name):
            barrier.wait(timeout=4)
            return self.run_event(name)["outcome"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(attempt, ["push", "workflow_dispatch"]),
                                  ["dispatched", "already_reserved_no_new_effect"])

    def test_wrong_sender_both_inputs_denied_without_state(self):
        for name in ("push", "workflow_dispatch"):
            env, data = event(name)
            data["sender"]["type"] = "Bot"
            with self.assertRaises(PermissionError):
                launch(env, data, FIXTURE, self.state)
        self.assertFalse(self.state.exists())

    def test_other_ref_event_and_rerunner_denied_without_state(self):
        for k,v in [("GITHUB_REF", "refs/heads/main"), ("GITHUB_EVENT_NAME", "schedule"),
                    ("GITHUB_TRIGGERING_ACTOR", "other"), ("GITHUB_REPOSITORY", "other/fork")]:
            env, data = event("workflow_dispatch")
            env[k] = v
            with self.assertRaises(PermissionError):
                launch(env, data, FIXTURE, self.state)
        self.assertFalse(self.state.exists())

    def test_fixture_rev_mismatch_denied_without_state(self):
        other = self.state.parent / "wrong.json"
        other.write_bytes(FIXTURE.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            launch(*event("workflow_dispatch"), other, self.state)
        self.assertFalse(self.state.exists())
