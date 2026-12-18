"""Bounded ancestry regression suite for isolated compare-and-swap."""
import unittest
from anchored_ancestry import anchored_attempt

BASE, EXPECTED, OTHER, ATTEMPT, NEXT, REWRITE, MERGE = [x * 40 for x in "abcdef0"]
GRAPH = {EXPECTED:[BASE], OTHER:[EXPECTED], ATTEMPT:[EXPECTED], NEXT:[ATTEMPT],
         REWRITE:[BASE], MERGE:[REWRITE, ATTEMPT]}

class Cases(unittest.TestCase):
    def test_exact_candidate_is_present_under_descendant(self):
        self.assertTrue(anchored_attempt(ATTEMPT, NEXT, BASE, GRAPH.__getitem__))

    def test_sibling_commit_is_a_proven_conflict(self):
        self.assertFalse(anchored_attempt(ATTEMPT, OTHER, BASE, GRAPH.__getitem__))

    def test_same_base_rewrite_is_ambiguous(self):
        with self.assertRaisesRegex(ValueError, "reviewed base alone"):
            anchored_attempt(ATTEMPT, REWRITE, BASE, GRAPH.__getitem__)

    def test_non_first_parent_match_does_not_count(self):
        with self.assertRaisesRegex(ValueError, "linear"):
            anchored_attempt(ATTEMPT, MERGE, BASE, GRAPH.__getitem__)

    def test_traversal_budget_is_hard(self):
        with self.assertRaisesRegex(ValueError, "budget"):
            anchored_attempt(ATTEMPT, NEXT, BASE, GRAPH.__getitem__, limit=1)

    def test_cycle_fails_closed(self):
        def read(node):
            return [NEXT] if node == NEXT else GRAPH[node]
        with self.assertRaisesRegex(ValueError, "repeated"):
            anchored_attempt(ATTEMPT, NEXT, BASE, read)

if __name__ == "__main__":
    unittest.main()
