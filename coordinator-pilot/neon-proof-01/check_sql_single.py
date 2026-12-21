"""Test SQL semantics with PostgreSQL single-user mode, without any socket."""
import hashlib, re, subprocess, sys, tempfile
from pathlib import Path
import probe

bindir = Path(sys.argv[1])
share = sys.argv[2:] 
n, x = '1' + '0' * 31, '1' + '0' * 30 + '1'
def subst(s):
    for name, value in dict(nonce=n, probe_nonce=x, digest=probe.PAYLOAD).items():
        s = s.replace(":'" + name + "'", "'" + value + "'")
    return s
def psql_meta_removed(s):
    return ''.join(line+'\n' for line in s.splitlines() if not line.lstrip().startswith(('\\', '--')))
def wire(s):
    return ''.join(' '.join(stmt.split())+';\n' for stmt in s.split(';') if stmt.strip())
with tempfile.TemporaryDirectory(prefix='doti-pg-single-') as root:
    db = str(Path(root)/'db')
    subprocess.run([bindir/'initdb','-D',db,'--locale=C','--encoding=UTF8',
                '-A','trust','--no-instructions',*share],check=True,stdout=subprocess.DEVNULL)
    def run(s):
        p = subprocess.run([bindir/'postgres','--single','-D',db,
                        '-c','log_error_verbosity=verbose','postgres'],
                           input=wire(s),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True)
        return p.stdout
    setup=psql_meta_removed(Path(__file__).with_name('bootstrap.sql').read_text())
    setup=setup[:setup.index("SELECT format(")]+'COMMIT;'
    assert 'ERROR:' not in run(setup)
    writer = subst(probe.WRITER.removeprefix(probe.IDENTITY))
    o=run('SET SESSION AUTHORIZATION neon_proof_writer;'+writer)
    assert 'ERROR:' not in o and '"COMMITTED"' in o, o
    hashes=re.findall(r'"STAGED:([0-9a-f]{64})"',o); assert len(hashes)==1, o
    h=hashes[0]
    rows=run("SELECT receipt::text FROM neon_proof_01.receipt;")
    uuid=re.findall(r'= "([0-9a-f-]{36})"',rows)
    assert len(uuid)==1 and hashlib.sha256(uuid[0].encode()).hexdigest()==h, rows
    print('PASS writer: actual committed receipt, matching independent hash')
    o=run('SET SESSION AUTHORIZATION neon_proof_verifier;'+subst(probe.LOOKUP)+
          "BEGIN READ WRITE; INSERT INTO neon_proof_01.receipt (nonce,payload_digest) VALUES ('"+x+"','"+probe.PAYLOAD+"'); ROLLBACK;"+
          subst(probe.LOOKUP))
    assert o.count(f'"OBSERVED:1:{h}:0"')==2 and '42501: permission denied for table receipt' in o, o
    print('PASS verifier: two matching lookups and native SQLSTATE 42501')
    o=run('SET SESSION AUTHORIZATION neon_proof_writer;'+writer)
    assert '23505: duplicate key value' in o and '= "STAGED:' not in o, o
    print('PASS duplicate INSERT: PostgreSQL SQLSTATE 23505')
    o=run('SELECT count(*) FROM neon_proof_01.receipt;')
    assert '= "1"' in o, o
    print('PASS exactly one persisted row remains')
    print('4 native SQL cases passed. psql output and Neon connect were not exercised.')
