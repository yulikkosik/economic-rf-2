"""Exact bundled local PG18.7 authz fixture. Never runs against server or user SQL."""
from pathlib import Path
import re, hashlib, os, subprocess, tempfile, argparse, sys
ROOT=Path(__file__).resolve().parent
PIN_SCHEMA="e52590cf3705d3a50ada84136e7dc803cf8be04f455eca85cbebf1a5208cf28f"
PIN_MODULE="70dae1518ff11ffc2bd10d7619b827fb419d0cf2bb7875c4088c68e3ad190df2"
PIN_FIXTURE="44afe6babdb1d7cd4fc727c3bb10bf67308163e4d63a1937fbf539521ee89f58"
PASS="PASS_NATIVE_MIGRATION_ACL_LOCAL"
NEG="END_NATIVE_MIGRATION_ACL_NEGATIVE"
class Hold(RuntimeError): pass
def read_exact(path,pin):
    if path.is_symlink() or not path.is_file():
        raise Hold("source not regular")
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pin:
        raise Hold("source digest mismatch")
    return raw.decode("utf-8",errors="strict")

def marker_count(output,marker):
    # Do not accept SQL echoes, diagnostic text or marker substring.
    return len(re.findall(r'^\s*1: \?column\? = "'+re.escape(marker)+r'"\s*\(typeid = 25, len = -1, typmod = -1, byval = f\)\s*$',output,re.M))
def classify(output,code,mode):
    errors=re.findall(r'\b(ERROR|FATAL|PANIC):\s*([^\n]*)',output)
    if code!=0: raise Hold("nonzero process")
    if mode=="positive":
        if errors or marker_count(output,PASS)!=1 or marker_count(output,NEG):
            raise Hold("positive evidence invalid")
    elif mode in ("negative","negative-column","negative-function","negative-public"):
        # Exactly the injected ACL assertion; stop at that assertion then rollback.
        if errors!=[("ERROR", {"negative":"table ACL","negative-column":"table ACL","negative-function":"function ACL fixture_atomic_migrate","negative-public":"function ACL fixture_manifest"}[mode])] or marker_count(output,NEG)!=1 or marker_count(output,PASS):
            raise Hold("negative evidence invalid")
    else: raise Hold("unknown mode")

def render(mode):
    schema=read_exact(ROOT/"full_state.sql",PIN_SCHEMA)
    fixture=read_exact(ROOT/"privilege_fixture.sql",PIN_FIXTURE)
    module=read_exact(ROOT/"atomic_migration.sql",PIN_MODULE)
    body=fixture
    if any(x.lstrip().startswith("\\") for x in body.splitlines()): raise Hold("unexpected metacommand")
    marker=PASS
    if mode in ("negative","negative-column","negative-function","negative-public"):
        needle="DO $$\nDECLARE j record; principal text; allowed text[];"
        after="\nINSERT INTO core62_authority_candidate.plan_state"
        if body.count(needle)!=1 or body.count(after)!=1: raise Hold("unknown negative fixture layout")
        grant={
            "negative":"GRANT SELECT ON core62_authority_candidate.dispatch_run_claims TO fixture_writer;",
            "negative-column":"GRANT UPDATE(plan_id) ON core62_authority_candidate.dispatch_proof_claims TO fixture_reconciler;",
            "negative-function":"GRANT EXECUTE ON FUNCTION core62_authority_candidate.fixture_atomic_migrate(text,jsonb,text,text,jsonb) TO fixture_reconciler;",
            "negative-public":"GRANT EXECUTE ON FUNCTION core62_authority_candidate.fixture_manifest(text) TO PUBLIC;",
        }[mode]
        body=body.split(after,1)[0].replace(needle,grant+"\n"+needle)+"\nROLLBACK;\n"
        marker=NEG
    elif mode!="positive": raise Hold("unknown mode")
    raw="DO $$ BEGIN IF current_database()<>'core62_fixture' THEN RAISE EXCEPTION 'wrong disposable DB'; END IF; END $$;\n"+schema+"\n"+module+"\n"+body+"\nSELECT '"+marker+"';\n"
    raw='\n'.join(line for line in raw.splitlines() if not line.lstrip().startswith('--'))
    tok=re.compile(r"\$\$.*?\$\$|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|;|[^;'\"$]+|\$",re.S)
    parts=[]; lines=[]; pos=0
    for m in tok.finditer(raw):
        if m.start()!=pos: raise Hold("unparsed SQL")
        pos=m.end(); t=m.group(); parts.append(t)
        if t==';':
            lines.append(''.join(parts).strip().replace('\n',' '));parts=[]
    if pos!=len(raw) or ''.join(parts).strip(): raise Hold("unparsed SQL tail")
    return '\n'.join(lines)+'\n'

def staged_runtime(stage_root):
    p=Path(stage_root)
    if not p.is_absolute() or p.resolve()!=p or p.name!="pg18-local": raise Hold("explicit local staged runtime root required")
    pin=p/"latest-setup"
    if pin.is_symlink() or not pin.is_file(): raise Hold("missing staged pointer")
    stage=Path(pin.read_text().strip())
    if stage.resolve()!=stage or stage.parent!=p or not stage.name.startswith("setup."):
        raise Hold("invalid staged runtime")
    binary=stage/"runtime/usr/lib/postgresql/18/bin"
    lib=stage/"runtime/usr/lib/x86_64-linux-gnu"
    for name in ("postgres","initdb"):
        exe=binary/name
        if not exe.is_file() or exe.resolve()!=exe:raise Hold("noncanonical staged binary")
    return binary,lib

def run(mode,stage_root):
    sql=render(mode)
    b,libs=staged_runtime(stage_root)
    with tempfile.TemporaryDirectory(prefix="core62-pg-local-",dir="/tmp") as tmp:
        # No inherited PG*, shell, HOME, proxy or secret env. Absolute executables.
        env={"PATH":"/usr/bin:/bin","HOME":tmp,"TMPDIR":tmp,"LANG":"C","LC_ALL":"C",
             "TZ":"UTC","LD_LIBRARY_PATH":str(libs)}
        def invoke(exe,args,data=None):
            return subprocess.run([str(b/exe),*args],input=data,text=True,stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT,env=env,cwd=tmp,timeout=40,check=False)
        v=invoke("postgres",["--version"])
        if v.returncode or not re.fullmatch(r"postgres \(PostgreSQL\) 18\.7(?: [^\n]*)?\n?",v.stdout):
            raise Hold("expected PG18.7 only")
        db=str(Path(tmp)/"db")
        i=invoke("initdb",["-D",db,"-U","postgres","--no-locale","--encoding=UTF8","-A","trust"])
        if i.returncode or re.search(r'\b(ERROR|FATAL|PANIC):',i.stdout): raise Hold("initdb failed")
        c=invoke("postgres",["--single","-D",db,"-c","exit_on_error=on","-c","jit=off","postgres"],
                 "CREATE DATABASE core62_fixture;\n")
        if c.returncode or re.search(r'\b(ERROR|FATAL|PANIC):',c.stdout): raise Hold("create fixture failed")
        f=invoke("postgres",["--single","-D",db,"-c","jit=off","core62_fixture"],sql)
        classify(f.stdout,f.returncode,mode)
        return f.stdout

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage-root",required=True)
    p.add_argument("--mode",choices=["positive","negative","negative-column","negative-function","negative-public"],required=True)
    args=p.parse_args()
    try:
        output=run(args.mode,args.stage_root)
    except (Hold,OSError,UnicodeError,subprocess.TimeoutExpired) as exc:
        print("HOLD:",exc,file=sys.stderr);return 3
    print(output,end="")
    print('verified_local_fixture=true; independent_server_logins=false; runtime_verified=false; activation=false')
    return 0
if __name__=="__main__": sys.exit(main())
