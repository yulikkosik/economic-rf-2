import unittest
from confirm_sandbox_write import confirm_write

WANT, OLD, OTHER = ('a'*40,'b'*40,'c'*40)

class ProofTests(unittest.TestCase):
    def setUp(self):
        self.log=[]
        self.t=0
    def fake_wait(self,d):
        self.t += d
    def run_case(self, reader, relation):
        return confirm_write(WANT, reader, relation, lambda *x: self.log.append(x),
                             transient=(OSError,), now=lambda:self.t, wait=self.fake_wait)
    def test_stale_then_match(self):
        heads=iter([OLD,WANT])
        self.assertTrue(self.run_case(lambda d:next(heads), lambda *args:False))
        self.assertEqual([x[1] for x in self.log],[OLD,WANT])
    def test_proven_descendant(self):
        self.assertTrue(self.run_case(lambda d:OTHER,lambda w,h,d:(w,h)==(WANT,OTHER)))
    def test_unrelated_stays_unknown(self):
        self.assertFalse(self.run_case(lambda d:OTHER,lambda *args:False))
        self.assertEqual(sum(x[2]=='read' for x in self.log),4)
        self.assertEqual(self.log[-1][2],'unconfirmed')
    def test_transient_get_error_recovers(self):
        seen=[]
        def read(d):
            seen.append(d)
            if len(seen)==1:
                raise OSError("temporary")
            return WANT
        self.assertTrue(self.run_case(read, lambda *args: False))
        self.assertEqual(seen,[8,8])
    def test_exhausted_deadline_does_not_authorize(self):
        def late(d):
            self.t=d
            return WANT
        self.assertFalse(self.run_case(late,lambda *args:False))
    def test_broken_sha_fails_closed(self):
        with self.assertRaises(ValueError):
            self.run_case(lambda d:'not-a-sha',lambda *args:True)
    def test_transient_ancestry_uncertainty_is_not_success(self):
        def prove(*args):
            raise OSError("unobserved history")
        self.assertFalse(self.run_case(lambda d:OLD,prove))
        self.assertEqual(sum(x[2]=='OSError' for x in self.log),4)
