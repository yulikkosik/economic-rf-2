"""Candidate-only dispatcher guard tests (offline, no real data writes)."""
import os
import stat
import unittest
import test_dispatcher as pilot
from test_dispatcher import FakeAdapter, IngestionError


class GuardTests(unittest.TestCase):
    setUp = pilot.TestDispatcher.setUp
    tearDown = pilot.TestDispatcher.tearDown
    run_dispatch = pilot.TestDispatcher.run_dispatch

    def test_existing_symlink_does_not_fetch(self):
        self.artifact.parent.mkdir(parents=True)
        self.artifact.symlink_to(self.root / "missing")
        adapter = FakeAdapter([self.request], self.payload)
        with self.assertRaisesRegex(IngestionError, "existing artifact"):
            self.run_dispatch(adapter)
        self.assertEqual(adapter.fetch_calls, 0)
        self.assertTrue(stat.S_ISLNK(os.lstat(self.artifact).st_mode))
        self.assertFalse(self.output_dir.exists())

    def test_over_budget_never_fetches(self):
        adapter = FakeAdapter([self.request, self.request], self.payload)
        with self.assertRaisesRegex(IngestionError, "budget exceeded"):
            self.run_dispatch(adapter, max_candidates=1)
        self.assertEqual(adapter.fetch_calls, 0)
        self.assertFalse(self.output_dir.exists())

    def test_interrupted_job_cannot_resume_unknown_result(self):
        class InterruptedAdapter(FakeAdapter):
            def fetch(self, url):
                raise SystemExit(17)

        with self.assertRaises(SystemExit):
            self.run_dispatch(InterruptedAdapter([self.request], self.payload))
        self.assertFalse(self.artifact.exists())
        self.assertTrue(self.artifact.with_name("dispatch.json.intent").is_file())
        successor = FakeAdapter([self.request], self.payload)
        with self.assertRaisesRegex(IngestionError, "reconcile without retry"):
            self.run_dispatch(successor)
        self.assertEqual(successor.fetch_calls, 0)


if __name__ == "__main__":
    unittest.main()
