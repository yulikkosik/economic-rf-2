import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import native_runner as r

def marker(m):
    return f'\t 1: ?column? = "{m}"\t(typeid = 25, len = -1, typmod = -1, byval = f)\n'
class ClassifierTests(unittest.TestCase):
    def test_exact_positive(self): r.classify(marker(r.PASS),0,"positive")
    def test_error_then_pass(self):
        with self.assertRaises(r.Hold):r.classify("backend> ERROR: fatal fixture violation\n"+marker(r.PASS),0,"positive")
    def test_missing_duplicate_and_echo(self):
        for s in ("",marker(r.PASS)*2,"SELECT '"+r.PASS+"';\n",marker(r.PASS+"2")):
            with self.subTest(s=s):
                with self.assertRaises(r.Hold):r.classify(s,0,"positive")
    def test_nonzero(self):
        with self.assertRaises(r.Hold):r.classify(marker(r.PASS),1,"positive")
    def test_negative_exact(self):r.classify("ERROR:  table ACL\n"+marker(r.NEG),0,"negative")
    def test_negative_wrong_or_extra(self):
        for s in ("ERROR: table ACL extra\n","ERROR: table ACL\nERROR: other\n","FATAL: table ACL\n",""):
            with self.subTest(s=s):
                with self.assertRaises(r.Hold):r.classify(s+marker(r.NEG),0,"negative")
    def test_negative_pass_marker_injected(self):
        with self.assertRaises(r.Hold):r.classify("ERROR: table ACL\n"+marker(r.NEG)+marker(r.PASS),0,"negative")
    def test_pinned_schema_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"full_state.sql").write_bytes((r.ROOT/"full_state.sql").read_bytes()+b"\n")
            with patch.object(r,"ROOT",root):
                with self.assertRaisesRegex(r.Hold,"digest mismatch"):r.render("positive")
    def test_source_symlink_denied(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"full_state.sql").symlink_to(r.ROOT/"full_state.sql")
            with patch.object(r,"ROOT",root):
                with self.assertRaisesRegex(r.Hold,"regular"):r.render("positive")
    def test_bad_stage_pointer(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"pg18-local";root.mkdir();(root/"latest-setup").write_text("/tmp/setup.outside")
            with self.assertRaisesRegex(r.Hold,"invalid staged runtime"):r.staged_runtime(root)
class NativeTests(unittest.TestCase):
    def test_native_positive_and_negative(self):
        stage=os.environ["CORE62_TEST_STAGE"]
        # Ambient credentials and server destination must have no influence.
        with patch.dict(os.environ,{"PGHOST":"127.0.0.1","PGPORT":"1","PGDATABASE":"wrong","PGPASSWORD":"SYNTHETIC_FIXTURE_ONLY","PGSERVICE":"wrong"}):
            positive=r.run("positive",stage)
            negative=r.run("negative",stage)
            negative_column=r.run("negative-column",stage)
        self.assertEqual(r.marker_count(positive,r.PASS),1)
        self.assertIn("ERROR:  table ACL",negative)
        self.assertEqual(r.marker_count(negative,r.NEG),1)
        self.assertEqual(r.marker_count(negative_column,r.NEG),1)
        self.assertIn("ERROR:  table ACL",negative_column)
        # Follow-up on actual engine evidence: even exact positive marker forged
        # after real native ACL denial cannot turn it into an accepted result.
        with self.assertRaises(r.Hold):r.classify(negative+marker(r.PASS),0,"positive")
        with self.assertRaises(r.Hold):r.classify(negative_column+marker(r.PASS),0,"negative-column")
    def test_cleanup(self):
        # Track temp dirs used by runner on success and HOLD after actual output.
        stage=os.environ["CORE62_TEST_STAGE"]
        original=tempfile.TemporaryDirectory; used=[]
        def track(*a,**kw):
            v=original(*a,**kw);used.append(Path(v.name));return v
        with patch.object(r.tempfile,"TemporaryDirectory",side_effect=track):
            r.run("positive",stage)
            with patch.object(r,"classify",side_effect=r.Hold("injected verifier HOLD")):
                with self.assertRaises(r.Hold):r.run("positive",stage)
        self.assertEqual(len(used),2)
        self.assertTrue(all(not p.exists() for p in used))
if __name__=="__main__":unittest.main()
