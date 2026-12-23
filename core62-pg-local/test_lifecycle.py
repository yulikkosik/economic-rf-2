"""Independent pinned PostgreSQL combined lifecycle in a fresh isolated cluster."""
import os,re,subprocess,tempfile,unittest
from pathlib import Path
import native_runner as r
import package_builder as b
def flatten(raw):
    raw='\n'.join(line for line in raw.splitlines() if not line.lstrip().startswith('--'))
    tok=re.compile(r"\$\$.*?\$\$|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|;|[^;'\"$]+|\$",re.S)
    pos=0;parts=[];lines=[]
    for m in tok.finditer(raw):
        assert m.start()==pos;pos=m.end();t=m.group();parts.append(t)
        if t==';':lines.append(''.join(parts).strip().replace('\n',' '));parts=[]
    assert pos==len(raw) and not ''.join(parts).strip()
    return '\n'.join(lines)+'\n'
class LifecycleTests(unittest.TestCase):
    def test_actual_three_backend_lifecycle(self):
        binary,libs=r.staged_runtime(os.environ['CORE62_TEST_STAGE'])
        sql=r.read_exact(r.ROOT/'full_state.sql',r.PIN_SCHEMA)
        roles=r.read_exact(r.ROOT/'lifecycle_roles.sql',b.PINS['lifecycle_roles.sql'])
        with tempfile.TemporaryDirectory(prefix='core62-lifecycle-',dir='/tmp') as d:
            env={'PATH':'/usr/bin:/bin','HOME':d,'TMPDIR':d,'LANG':'C','LC_ALL':'C','TZ':'UTC','LD_LIBRARY_PATH':str(libs)}
            db=str(Path(d)/'db')
            def run(exe,args,data=None):
                p=subprocess.run([str(binary/exe),*args],input=data,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env,cwd=d,timeout=40)
                self.assertEqual(p.returncode,0,p.stdout)
                self.assertNotRegex(p.stdout,r'\b(ERROR|FATAL|PANIC):')
                return p.stdout
            self.assertRegex(run('postgres',['--version']),r'^postgres \(PostgreSQL\) 18\.7(?: [^\n]*)?\n?$')
            run('initdb',['-D',db,'-U','postgres','--no-locale','--encoding=UTF8','-A','trust'])
            run('postgres',['--single','-D',db,'-c','exit_on_error=on','-c','jit=off','postgres'],"CREATE DATABASE core62_fixture;\n")
            for phase in ('setup','restart','final'):
                name='lifecycle_'+phase+'.sql'
                raw="DO $$ BEGIN IF current_database()<>'core62_fixture' THEN RAISE EXCEPTION 'wrong disposable DB'; END IF; END $$;\n"
                if phase=='setup':raw+=sql+'\n'+roles+'\n'
                raw+=r.read_exact(r.ROOT/name,b.PINS[name])
                mark='PASS_COMBINED_'+phase.upper()
                out=run('postgres',['--single','-D',db,'-c','jit=off','core62_fixture'],flatten(raw+"\nSELECT '"+mark+"';\n"))
                self.assertEqual(r.marker_count(out,mark),1,out)
if __name__=='__main__':unittest.main()
