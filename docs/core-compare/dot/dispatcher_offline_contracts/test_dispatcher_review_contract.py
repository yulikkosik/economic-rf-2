import hashlib,json,unittest
from dataclasses import replace
from dispatcher_review_contract import Intent,Evidence,classify_write,review_references

class ContractTests(unittest.TestCase):
 def test_reconciliation_table(self):
    i=Intent("owner/repo","refs/heads/scratch","a"*40,"b"*40,"c"*64,"op1")
    e=Evidence(i.repository,i.ref,i.candidate,i,"exact",True)
    for name,p,w in [
      ("exact",e,"applied"),
      ("ancestor",replace(e,observed_head="d"*40,relation="verified_ancestor"),"applied"),
      ("own unrelated",replace(e,observed_head="d"*40,relation="unrelated"),"hold"),
      ("stale head",replace(e,observed_head=i.parent,relation="unchanged"),"hold"),
      ("explicit deny",replace(e,observed_head=i.parent,relation="unchanged",explicit_rejection=True),"not_applied_needs_fresh_admission"),
      ("inconsistent deny",replace(e,explicit_rejection=True),"hold"),
      ("foreign ref",replace(e,ref="refs/heads/other"),"hold"),
      ("foreign repo",replace(e,repository="someone/other"),"hold"),
      ("different intent",replace(e,identity=replace(i,operation="op2")),"hold"),
      ("different digest",replace(e,identity=replace(i,payload="d"*64)),"hold"),
      ("unverified",replace(e,authoritative=False),"hold"),
      ("missing",None,"hold"),
    ]:
      with self.subTest(name=name): self.assertEqual(classify_write(i,p),w)

 def test_contract_table(self):
    path="data/admission_queue/passports/synthetic.json"
    body=json.dumps({"id":"synthetic","review":{"decision":"approved_research_only","reviewer":"fixture"}}).encode()
    good={"path":path,"sha256":hashlib.sha256(body).hexdigest()}
    self.assertEqual(review_references({"version":1,"approved":[good]},{path:body}),{"reviewable_refs":1,"dispatch_authorized":False})
    self.assertEqual(review_references({"version":1,"approved":[]},{}),{"reviewable_refs":0,"dispatch_authorized":False})
    for name,rows,files in [
       ("duplicate",[good,good],{path:body}),
       ("digest",[dict(good,sha256="a"*64)],{path:body}),
       ("missing",[good],{}),
       ("other directory",[dict(good,path="private/key.json")],{path:body}),
       ("traversal",[dict(good,path="data/admission_queue/passports/../key.json")],{path:body}),
       ("bad entry",[{"ref":path}],{path:body}),
       ("nonlist",{},{}),
       ("limit",[good]*11,{path:body}),
    ]:
      with self.subTest(name=name),self.assertRaises(ValueError): review_references({"version":1,"approved":rows},files)
    for bad in [b'{"id":"p","review":{"decision":"approved_research_only","reviewer":" "}}',
                b'{"id":"p","review":{"decision":"pending","reviewer":"fixture"}}',
                b'{"id":"p","id":"q","review":{"decision":"approved_research_only","reviewer":"s"}}']:
      with self.subTest(bad=bad),self.assertRaises(ValueError):
        review_references({"version":1,"approved":[dict(good,sha256=hashlib.sha256(bad).hexdigest())]},{path:bad})
