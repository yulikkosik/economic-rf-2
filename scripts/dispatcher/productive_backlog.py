"""Productive fallback for a specifically reviewed legal-series recipe; fail closed."""
import csv,hashlib,io,json,pathlib,re,subprocess,sys,urllib.request,urllib.parse
import archive_fallback
ROOT=pathlib.Path(".")
RECIPE=ROOT/"data/dispatcher/productive_recipe.json"
B=ROOT/"reports/block0051"
def need(x,m):
    if not x: raise ValueError(m)
def cmd(*args):return subprocess.check_output(args,text=True)
def load(p):return json.loads(p.read_text())
def digest(b):return hashlib.sha256(b).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n")
def recipe():
    r=load(RECIPE)
    need(r["version"]==1 and re.fullmatch(r"[a-z0-9_]+",r["id"]),"recipe identity")
    need(r["code"]=="SANCTION_ADD" and r["year"]==2021 and len(r["sources"])==5,"reviewed recipe scope")
    return r
def folder(r):return ROOT/"data/dispatcher/productive_runs"/r["id"]
def read_table(p):return list(csv.DictReader(io.StringIO(p)))
def legal_plan():
    r=recipe();p=folder(r)/"result.json"
    t=next(x for x in read_table((B/"table1.csv").read_text()) if x["code"]==r["code"])
    missing=[k for k in r["quarters"] if t[k]==""]
    return {"ready":len(missing)==4 and not p.exists(),"missing":missing,"receipt_exists":p.exists(),"recipe":r["id"],"max_new_cells":len(missing)}
def plan():
    p=legal_plan()
    if p["ready"]:return p
    fallback=archive_fallback.plan()
    return {**fallback,"blocked_legal_recipe":p["recipe"],"legal_receipt_exists":p["receipt_exists"]}
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urllib.parse.urlsplit(newurl)
        need(u.scheme=="https" and u.hostname=="eur-lex.europa.eu","unapproved redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def source(url,out,key):
    u=urllib.parse.urlsplit(url);need(u.scheme=="https" and u.hostname=="eur-lex.europa.eu","source host")
    req=urllib.request.Request(url,headers={"User-Agent":"EconomicRFResearch/1.0"})
    with urllib.request.build_opener(Redirect()).open(req,timeout=25) as resp:
        raw=resp.read(15000001);final=resp.geturl()
    need(raw.startswith(b"%PDF-") and len(raw)<=15000000,
         "not a bounded official PDF: source="+key+" final="+final+" bytes="+str(len(raw))+" prefix="+repr(raw[:32]))
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)/"source.pdf";p.write_bytes(raw)
        s=subprocess.check_output(["pdftotext","-layout",str(p),"-"],timeout=30)
    need(len(s)>400,"empty extracted text")
    path=out/(key+".txt");path.write_bytes(s)
    return {"path":str(path),"url":url,"final_url":final,"pdf_sha256":digest(raw),"text_sha256":digest(s),"blob":cmd("git","hash-object","-w",str(path)).strip()}
def dates(text):
    counts={}
    for l in text.splitlines():
        m=re.match(r"^\s*[‘']?(\d+)\.\s+.*?(?<!\d)(11\.10\.2021|13\.12\.2021)[’'.]?\s*$",l)
        if m:
            counts.setdefault(m[2],[]).append(int(m[1]))
    return counts
def validate(r,src):
    txt={k:pathlib.Path(v["path"]).read_text() for k,v in src.items()}
    front="\f".join(txt["snapshot"].split("\f")[:3])
    need("13.12.2021" in front and set(re.findall(r"2021/\d+",front))==set(r["amendments"]),"complete 2021 amendment index")
    for k in ("march","september"):
        t=" ".join(txt[k].split())
        need("should be amended" in t and "are replaced" in t and "shall be added to the list" not in t,"review-only operation "+k)
    for k,date,expected in [("october","11.10.2021",list(range(193,201))),("december","13.12.2021",list(range(201,204)))]:
        t=" ".join(txt[k].split())
        need("shall be added to the list" in t or "are added to the list" in t,"addition operation "+k)
        need(dates(txt[k]).get(date)==expected,"original addition ordinals "+k)
    need(dates(txt["snapshot"])=={"11.10.2021":list(range(193,201)),"13.12.2021":list(range(201,204))},"consolidated exact new rows")
def replace(s,a,b):
    need(s.count(a)==1,"unique patch anchor "+a[:100])
    return s.replace(a,b)
def guard(old,expected):
    new=read_table((B/"table1.csv").read_text());need(len(old)==len(new)==38,"table size")
    changes={}
    for a,z in zip(old,new):
        need(all(a[k]==z[k] for k in ("code","indicator","geography","unit","frequency","status","expected")),"metadata changed")
        if a["code"]!="SANCTION_ADD":need(a==z,"unrelated row changed")
        else:need(int(z["confirmed"])==int(a["confirmed"])+len(expected),"confirmed delta")
        for k in list(a)[10:]:
            if a[k]!=z[k]:
                need(a["code"]=="SANCTION_ADD" and k in expected and a[k]=="" and z[k]==str(expected[k]),"unexpected data change")
                changes[k]=int(z[k])
    need(changes==expected,"exact delta")
    for name in ("table2.csv","table3.csv","table4.csv","model_candidates.csv"):
        need((B/name).read_bytes()==subprocess.check_output(["git","show","HEAD:"+str(B/name)]),"forecast changed "+name)
    s=load(B/"summary.json")
    need(s["catalog_cells"]==sum(int(x["filled"]) for x in old)+len(expected) and s["catalog_expected"]==6230,"summary delta")
    need(s["confirmed_cells"]==sum(int(x["confirmed"]) for x in old)+len(expected),"summary confirmed")
    return s
def integrate(r,src,out):
    p=B/"build_tables.mjs";v=B/"verify_tables.mjs"
    s=p.read_text();t=v.read_text()
    old=read_table((B/"table1.csv").read_text())
    pfile=out/"passport.json"
    passport={"code":r["code"],"scope":r["scope"],"sources":src,"monthly":r["months"],"quarters":r["quarters"],"events":r["events"],"amendments":r["amendments"],"review_urls":r["source_review"]}
    dump(pfile,passport);blob=cmd("git","hash-object","-w",str(pfile)).strip()
    pins={"eu21Passport":{"path":str(pfile),"blob":blob,"ref":"engie-chat-sync"}}
    for k,x in src.items():pins["eu21_"+k]={"path":x["path"],"blob":x["blob"],"ref":"engie-chat-sync"}
    prefix="\n".join("  "+json.dumps(k)+": "+json.dumps(x)+"," for k,x in pins.items())
    s=replace(s,'  "eu1920Passport":',prefix+'\n  "eu1920Passport":')
    anchor=' const brazil=series.get("EXPORT"),'
    block=r''' const p21=JSON.parse(inputs.eu21Passport);
 assert(p21.code==="SANCTION_ADD"&&Object.keys(p21.monthly).length===12,"2021 reviewed recipe");
 const legal21dates=(txt,date)=>txt.split("\n").filter(l=>/^\s*[‘']?\d+\.\s/.test(l)&&l.trim().replace(/[’'.]+$/,"").endsWith(date)).map(l=>+l.match(/^\s*[‘']?(\d+)\./)[1]);
 assert(JSON.stringify(legal21dates(inputs.eu21_october,"11.10.2021"))===JSON.stringify(Array.from({length:8},(_,i)=>193+i)),"2021 October original rows");
 assert(JSON.stringify(legal21dates(inputs.eu21_december,"13.12.2021"))===JSON.stringify([201,202,203]),"2021 December original rows");
 assert(p21.amendments.every(x=>inputs.eu21_snapshot.split("\f").slice(0,3).join("").includes(x)),"2021 chronology");
 for(const [m,val] of Object.entries(p21.monthly)){
   const dates=Object.entries(p21.events).filter(([d])=>d.startsWith(m));
   assert(val===sum(dates.map(([,n])=>n)),"2021 count");
   add(legal,m,val,val?(m==="2021-10"?p21.sources.october.url:p21.sources.december.url):p21.sources.snapshot.url,legalStatus);legal.confirmedMonths.add(m);
   lineage.at(-1)[6]="2026-12-16";lineage.at(-1)[7]="Scoped original legal first listings; complete 2021 amendment chronology; automated reviewed recipe";
 }
'''
    s=replace(s,anchor,block+anchor)
    s=replace(s,"legal.cells.size===27&&","legal.cells.size===31&&Object.entries(p21.quarters).every(([p,n])=>legal.cells.get(p)===n)&&")
    t=replace(t,"(201[5-9]|2020)-","(201[5-9]|202[01])-")
    t=replace(t,"coreConfirmed===27&&","coreConfirmed===31&&")
    t=replace(t,'sanctions.filled==="27"&&sanctions.confirmed==="27"','Object.entries('+json.dumps(r["quarters"],separators=(",",":"))+').every(([p,n])=>sanctions[p]===String(n))&&sanctions.filled==="31"&&sanctions.confirmed==="31"')
    p.write_text(s);v.write_text(t)
    subprocess.run(["node",str(p)],check=True,timeout=45)
    report=cmd("node",str(v));(B/"verification.json").write_text(report)
    need(json.loads(report)["all_passed"],"verification failed")
    subprocess.run(["python3","scripts/engie_shared/render_status.py"],check=True,timeout=30)
    summary=guard(old,r["quarters"])
    return {"before":sum(int(x["filled"]) for x in old),"after":summary["catalog_cells"],"new_cells":4,"confirmed":summary["confirmed_cells"],"verification":json.loads(report)}
def run():
    r=recipe();p=legal_plan()
    if not p["ready"]:
        archive_fallback.run();return
    if not p["ready"]:
        print(json.dumps(p));return
    out=folder(r);out.mkdir(parents=True,exist_ok=False)
    src={};result={"recipe":r["id"],"status":"blocked","core_admissions":0,"sources":src}
    try:
        for k,url in r["sources"].items():src[k]=source(url,out,k)
        validate(r,src)
        result.update(integrate(r,src,out),status="admitted",core_admissions=4)
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        result["reason"]=str(e)[:500]
        # Restore all tracked files if verification or access fails; only evidence/receipt is publishable.
        subprocess.run(["git","restore","--worktree","--","reports/block0051","docs/chat-history/ENGIE-STATUS.md"],check=True)
    dump(out/"result.json",result);print(json.dumps(result,ensure_ascii=False))
def selftest():
    archive_fallback.selftest()
    need(dates("193. Name 11.10.2021\n194. Another 11.10.2021’\n201. Name 13.12.2021\npage 13.12.2021")=={"11.10.2021":[193,194],"13.12.2021":[201]},"parser")
    need(dates("193. Name 11.10.2020")=={},"reject wrong date")
    try:replace("a a","a","b")
    except ValueError:pass
    else:raise AssertionError("ambiguous anchor")
    print("productive recipe selftests passed")
if __name__=="__main__":
    if sys.argv[1]=="plan":print(json.dumps(plan()))
    elif sys.argv[1]=="run":run()
    elif sys.argv[1]=="selftest":selftest()
    else:raise ValueError("unknown command")
