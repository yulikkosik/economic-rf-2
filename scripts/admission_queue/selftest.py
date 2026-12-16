"""Local test fixtures only. Never publish synthetic observations."""
import csv, json, tempfile, shutil, unittest
from pathlib import Path
from copy import deepcopy
import queue as q

class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        for rel in ["data/catalog.csv","reports/block0051/table1.csv","reports/block0051/summary.json","data/admission_queue/registry.json"]:
            p=self.root/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(q.ROOT/rel,p)
        # Isolate the test series from future real admissions.
        fact=self.root/"reports/block0051/table1.csv"
        h,rs=q.read(fact)
        for r in rs:
            if r["code"]=="FED_SPEND":
                for period in h[10:]:r[period]=""
                r["filled"]="0";r["filled_pct"]="0";r["confirmed"]="0";r["status"]="no_admitted_observation"
        with fact.open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=h);w.writeheader();w.writerows(rs)
        self.cat=q.catalog(self.root)
        self.dir=self.root/"fixtures";self.dir.mkdir()
        self.e=self.dir/"evidence.txt";self.e.write_text("Synthetic unit-test fixture only; not economic evidence.\n",encoding="utf-8")
        self.d=self.dir/"data.csv";self.d.write_text("period,value,zero_documented\n2021-01,10,false\n2021-02,20,false\n2021-03,30,false\n2021-04,9,false\n2022-01,7,false\n",encoding="utf-8")
        self.p=self.dir/"passport.json";c=self.cat["FED_SPEND"]
        self.j={"id":"synthetic_test_only","code":"FED_SPEND","frequency":"M","aggregation":"sum","meaning":c["meaning"],"unit":c["unit"],"geography":c["geography"],"catalog_sha256":q.sha(self.root/"data/catalog.csv"),"status":q.STATUS,"strictly_confirmed":False,"source_url":"https://example.invalid/test","snapshot_date":"2026-12-15","review":{"decision":"approved_research_only","russian_official_inputs":"excluded_with_documented_provenance","definition_match":True,"complete_source_periods":True,"unit_verified":True,"reviewer":"synthetic test","method":"Synthetic test of explicit review fields, not a real review.","limitations":"Only synthetic testing, never publish."},"evidence":[self.ref(self.e)],"observations":self.ref(self.d)}
    def tearDown(self):self.tmp.cleanup()
    def ref(self,p):return {"path":str(p.relative_to(self.root)),"sha256":q.sha(p)}
    def registry(self):
        self.p.write_text(json.dumps(self.j,ensure_ascii=False),encoding="utf-8")
        return {"version":1,"approved":[self.ref(self.p)],"archive":[]}
    def rows(self):return q.validate(self.root,self.registry(),self.cat)
    def test_actual_ready_aggregation(self):
        r=self.rows();self.assertEqual(len(r),5)
        c=q.cells(r);self.assertEqual(c[("FED_SPEND","2021-Q1")],60)
        self.assertNotIn(("FED_SPEND","2021-Q2"),c);self.assertEqual(c[("FED_SPEND","2022-01")],7)
        p=q.plan(self.root,self.registry());self.assertEqual(len(p["ready_cells"]),2)
    def test_duplicate_column(self):
        path = self.root / "reports/block0051/table1.csv"
        path.write_text(path.read_text().replace("1991-Q2", "1991-Q1", 1))
        with self.assertRaisesRegex(ValueError, "duplicate table column"):
            q.facts(self.root)

    def test_invalid_date(self):
        self.j["snapshot_date"] = "2026-02-30"
        with self.assertRaises(ValueError):
            self.rows()

    def test_duplicate_evidence(self):
        self.j["evidence"].append(self.ref(self.e))
        with self.assertRaisesRegex(ValueError, "duplicate evidence"):
            self.rows()

    def test_empty_evidence(self):
        self.e.write_bytes(b"")
        self.j["evidence"] = [self.ref(self.e)]
        with self.assertRaisesRegex(ValueError, "empty evidence"):
            self.rows()

    def test_extra_observation_field(self):
        self.d.write_text(self.d.read_text().replace("false", "false,extra", 1))
        self.j["observations"] = self.ref(self.d)
        with self.assertRaisesRegex(ValueError, "observation row width"):
            self.rows()

    def test_wrong_units(self):
        self.j["unit"]="USD"
        with self.assertRaises(ValueError):self.rows()
    def test_no_review(self):
        self.j["review"]["definition_match"]=False
        with self.assertRaises(ValueError):self.rows()
    def test_changed_evidence(self):
        self.e.write_text("Changed bytes")
        with self.assertRaises(ValueError):self.rows()
    def test_official_input(self):
        self.j["review"]["russian_official_inputs"]="unknown"
        with self.assertRaises(ValueError):self.rows()
    def test_strict_confirmation_forbidden(self):
        self.j["strictly_confirmed"]=True
        with self.assertRaises(ValueError):self.rows()
    def test_no_zero_imputation(self):
        self.d.write_text("period,value,zero_documented\n2022-01,0,false\n")
        self.j["observations"]=self.ref(self.d)
        with self.assertRaises(ValueError):self.rows()
    def test_duplicates(self):
        self.d.write_text("period,value,zero_documented\n2022-01,1,false\n2022-01,1,false\n")
        self.j["observations"]=self.ref(self.d)
        with self.assertRaises(ValueError):self.rows()
    def test_scope(self):
        self.j["code"]="EXPORT"
        with self.assertRaises(ValueError):self.rows()
    def test_bad_path(self):
        self.j["observations"]={"path":"../outside.csv","sha256":"a"*64}
        with self.assertRaises(ValueError):self.rows()
    def test_conflict_and_idempotence(self):
        registry=self.registry();p=self.root/"reports/block0051/table1.csv"
        h,rows=q.read(p)
        for r in rows:
            if r["code"]=="FED_SPEND":
                r["2021-Q1"]="60";r["2022-01"]="7";r["filled"]="2";r["status"]=q.STATUS
        with p.open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=h);w.writeheader();w.writerows(rows)
        result=q.plan(self.root,registry);self.assertEqual(len(result["already_present"]),2);self.assertEqual(len(result["ready_cells"]),0)
        with self.assertRaises(ValueError):q.plan(self.root,{"version":1,"approved":[],"archive":[]})
        for r in rows:
            if r["code"]=="FED_SPEND":r["2021-Q1"]="61"
        with p.open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=h);w.writeheader();w.writerows(rows)
        with self.assertRaises(ValueError):q.plan(self.root,registry)
    def test_negative_or_future(self):
        for row in ["2022-01,-1,false","2026-12,1,false","2022-01,NaN,false"]:
            self.d.write_text("period,value,zero_documented\n"+row+"\n");self.j["observations"]=self.ref(self.d)
            with self.assertRaises(ValueError):self.rows()
if __name__=="__main__":unittest.main(verbosity=2)
