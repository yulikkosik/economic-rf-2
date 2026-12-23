"""Additional actual owner wrapper + migration function ACL negative controls."""
import os, unittest
from unittest.mock import patch
import native_runner as r
class AtomicNativeTests(unittest.TestCase):
    def test_native_migration_fn_boundaries(self):
        stage=os.environ["CORE62_TEST_STAGE"]
        with patch.dict(os.environ,{"PGHOST":"blocked.invalid","PGPASSWORD":"SYNTHETIC_ONLY"}):
            for mode,expected in (("negative-function","function ACL fixture_atomic_migrate"),("negative-public","function ACL fixture_manifest")):
                with self.subTest(mode=mode):
                    output=r.run(mode,stage)
                    self.assertIn("ERROR:  "+expected,output)
                    self.assertEqual(r.marker_count(output,r.NEG),1)
                    self.assertEqual(r.marker_count(output,r.PASS),0)
    def test_native_owner_wrapper(self):
        # Positive exact SQL exercises owner-only helper, rollback and exact full-ledger pin.
        stage=os.environ["CORE62_TEST_STAGE"]
        output=r.run("positive",stage)
        self.assertEqual(r.marker_count(output,r.PASS),1)
    def test_owner_module_pin_tamper(self):
        import tempfile,pathlib
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            for name in ('full_state.sql','privilege_fixture.sql','atomic_migration.sql'):
                (root/name).write_bytes((r.ROOT/name).read_bytes()+(b'\n' if name=='atomic_migration.sql' else b''))
            with patch.object(r,'ROOT',root):
                with self.assertRaisesRegex(r.Hold,'digest mismatch'):r.render('positive')
if __name__=='__main__':unittest.main()

class AtomicSourceImportTests(unittest.TestCase):
    def test_independent_atomic_source_import(self):
        import pathlib,sys,subprocess,hashlib
        path=r.ROOT/'run_atomic_migration.py'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),'83b40a31f6bed2fd1ee53014df18757c019cb316ed26f6c6de215743c25dc4c6')
        stage=os.environ['CORE62_TEST_STAGE'];r.staged_runtime(stage)
        result=subprocess.run([sys.executable,str(path)],env={'CORE62_TEST_STAGE':stage,'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C','TZ':'UTC'},stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,cwd=r.ROOT,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout)
        self.assertEqual(result.stdout.splitlines().count('PASS_NATIVE_ATOMIC_MIGRATION_FIXTURE_ONLY'),1,result.stdout)
        self.assertIn('PASS unchanged independently captured source',result.stdout)
