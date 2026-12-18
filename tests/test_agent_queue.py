import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import agent_queue as q


class Queue(unittest.TestCase):
    def setUp(self):
        self.db = dict(version=1, tasks=[q.smoke()], events=[])
        self.t = self.db["tasks"][0]
        self.db["tasks"] = [self.t]
        self.db["events"] = []
        self.t.update(status="queued", attempts=0, lease=None, prerequisites=[])

    def test_checked_in_queue(self):
        q.validate(json.loads(q.QUEUE.read_text()))

    def test_manual_failure_and_frozen_scope(self):
        self.t["owner"] = "astra"
        q.reserve(self.db, 0, set(), "a", self.t["id"])
        self.t["files"].append("another")
        with self.assertRaises(ValueError):
            q.validate(self.db)
        self.t["files"].pop()
        q.finish(self.db, self.t["id"], self.t["lease"]["token"], 1, False)
        self.assertEqual(self.t["status"], "failed")

    def test_dependencies_and_cycle(self):
        other = dict(q.smoke(), id="second", priority=0, prerequisites=[self.t["id"]])
        self.db["tasks"].append(other)
        self.t["prerequisites"] = ["second"]
        with self.assertRaises(ValueError):
            q.validate(self.db)
        self.t["prerequisites"] = []
        self.assertIs(q.reserve(self.db, 0, set(), "a"), self.t)

    def test_two_contenders(self):
        with tempfile.TemporaryDirectory() as directory:
            remote = Path(directory) / "repo.git"
            q.command("git", "init", "--bare", str(remote))
            for name in ("a", "b"):
                folder = Path(directory) / name
                q.command("git", "clone", str(remote), str(folder))
                with patch("scripts.agent_queue.command", side_effect=self.command_in(folder)):
                    q.command("git", "config", "user.name", "test")
                    q.command("git", "config", "user.email", "test@example.invalid")
                    if name == "a":
                        q.command("git", "switch", "-c", q.BASE)
                        (folder / "ops").mkdir()
                        (folder / q.QUEUE).write_text(json.dumps(self.db))
                        q.command("git", "add", ".")
                        q.command("git", "commit", "-m", "seed")
                        q.command("git", "push", "origin", q.BASE)
                    else:
                        q.command("git", "switch", q.BASE)
            for name in ("a", "b"):
                folder = Path(directory) / name
                db = copy.deepcopy(self.db)
                q.reserve(db, 1, set(), name)
                with patch.object(q, "QUEUE", folder / q.QUEUE), patch.object(q, "command", self.command_in(folder)):
                    if name == "a":
                        q.publish(db)
                    else:
                        with self.assertRaises(subprocess.CalledProcessError):
                            q.publish(db)
            saved = q.command("git", "-C", str(remote), "show", f"{q.BASE}:{q.QUEUE}")
            self.assertEqual(json.loads(saved)["tasks"][0]["run_url"], "a")

    @staticmethod
    def command_in(folder):
        original = q.command
        return lambda git, *args: original(git, "-C", str(folder), *args)

    def test_interrupted_and_stale(self):
        old = q.reserve(self.db, 1, set(), "a")["lease"]["token"]
        self.assertIsNone(q.reserve(self.db, 2, set(), "b"))
        q.reserve(self.db, 301, set(), "b")
        with self.assertRaises(ValueError):
            q.finish(self.db, self.t["id"], old, 302, True)
        q.reserve(self.db, 601, set(), "c")
        q.reserve(self.db, 901, set(), "d")
        self.assertEqual(self.t["status"], "failed")

    def test_close_and_replay(self):
        q.reserve(self.db, 0, set(), "a")
        q.finish(self.db, self.t["id"], self.t["lease"]["token"], 1, True)
        self.assertIsNone(q.reserve(self.db, 2, set(), "b"))
        self.assertEqual(self.t["status"], "done")
        self.assertEqual(len(self.db["events"]), 2)

    def test_api_unavailable(self):
        with patch.object(q, "command", side_effect=subprocess.TimeoutExpired("gh", 15)), patch.object(q.time, "sleep") as sleep:
            with self.assertRaises(RuntimeError):
                q.conflicts()
            self.assertEqual(sleep.call_count, 2)

    def test_pr_conflict(self):
        with patch.object(q, "api", side_effect=[[{"number": 41}, {"number": 42}],
                [{"filename": "adapter"}], [{"filename": "new", "previous_filename": q.GUIDE}]]):
            self.assertIsNone(q.reserve(self.db, 0, q.conflicts(), "a"))

    def test_pr_path_boundaries(self):
        self.t.update(owner="astra", files=["scripts/foo"])
        for path in ("scripts/foo/bar.py", "scripts", "scripts/foo"):
            with self.subTest(path=path):
                db = copy.deepcopy(self.db)
                self.assertIsNone(q.reserve(db, 0, {path}, "a", self.t["id"]))
                self.assertEqual(db, self.db)
        blocked = {"scripts/foobar/bar.py", "scripts/foo.py", "script"}
        self.assertIs(q.reserve(self.db, 0, blocked, "a", self.t["id"]), self.t)

    def test_no_admission(self):
        self.t["confirmed_new_cells"] = 1
        with self.assertRaises(ValueError):
            q.validate(self.db)

    def test_manual_only(self):
        self.t["owner"] = "copilot"
        for _ in range(2):
            self.assertIsNone(q.reserve(self.db, 0, set(), "a"))
        self.assertEqual(self.t["status"], "awaiting_human_launch")
        self.assertEqual(len(self.db["events"]), 1)

    def test_no_commands(self):
        self.t["acceptance_tests"] = ["arbitrary"]
        with self.assertRaises(ValueError):
            q.validate(self.db)
