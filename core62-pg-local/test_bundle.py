import hashlib, io, pathlib, tempfile, unittest, zipfile
import package_builder as b
class BundleTests(unittest.TestCase):
    def setUp(self):
        self.raw=b.build();self.pin=b.digest(self.raw);self.payload=b.verify(self.raw,self.pin)
    def test_deterministic(self):self.assertEqual(b.build(),self.raw)
    def test_original_pin(self):
        with self.assertRaises(b.Hold):b.verify(self.raw,'0'*64)
    def test_forged_trailer_prefix(self):
        for raw in (b'SECRET'+self.raw,self.raw+b'SECRET'):
            with self.assertRaises(b.Hold):b.verify(raw,b.digest(raw))
    def test_traversal_extra(self):
        for name in ('../secret','private.sqlite','/absolute','file.log','credentials.json'):
            raw=b.archive(dict(self.payload,**{name:b'bad'}))
            with self.assertRaises(b.Hold):b.verify(raw,b.digest(raw))
    def test_changed_bytes_without_manifest(self):
        new=dict(self.payload);new['full_state.sql']+=b'\n'
        raw=b.archive(new)
        with self.assertRaises(b.Hold):b.verify(raw,b.digest(raw))
    def test_coherent_forged_sql_with_rehashed_manifest(self):
        import json
        new=dict(self.payload);new['atomic_migration.sql']+=b'\n'
        m=json.loads(new[b.MANIFEST]);m['files']['atomic_migration.sql']={'bytes':len(new['atomic_migration.sql']),'sha256':b.digest(new['atomic_migration.sql'])};new[b.MANIFEST]=b.canonical(m)
        raw=b.archive(new)
        with self.assertRaisesRegex(b.Hold,'source pin'):b.verify(raw,b.digest(raw))
    def test_duplicate(self):
        mem=io.BytesIO(self.raw)
        with zipfile.ZipFile(mem,'a') as z:z.writestr('README.md',b'x')
        raw=mem.getvalue()
        with self.assertRaises(b.Hold):b.verify(raw,b.digest(raw))
    def test_manifest_forgery(self):
        new=dict(self.payload);new[b.MANIFEST]=new[b.MANIFEST].replace(b'false',b'true')
        raw=b.archive(new)
        with self.assertRaises(b.Hold):b.verify(raw,b.digest(raw))
