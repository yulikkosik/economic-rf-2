"""Native sequential disposable fixture; no remote server or live auth claims."""
import csv, hashlib, json, os, pathlib, re, subprocess, tempfile
D=pathlib.Path(__file__).resolve().parent
repo=D.parent.parent
workspace=repo.parent
root=pathlib.Path(os.environ.get('CORE62_TEST_STAGE',str(workspace/'pg18-local'))).resolve()
assert root.name=='pg18-local'
stage=pathlib.Path((root/'latest-setup').read_text().strip())
assert stage.parent==root and stage.name.startswith('setup.')
bin=stage/'runtime/usr/lib/postgresql/18/bin'
env={'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C','LD_LIBRARY_PATH':str(stage/'runtime/usr/lib/x86_64-linux-gnu')}
def run(exe,*args,sql=None):
    p=subprocess.run([str(bin/exe),*map(str,args)],input=sql,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env,timeout=30)
    if p.returncode: raise RuntimeError(p.stdout)
    return p.stdout
def flatten(sql):
    sql='\n'.join(line for line in sql.splitlines() if not line.lstrip().startswith('--'))
    tok=re.compile(r"\$\$.*?\$\$|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|;|[^;'\"$]+|\$",re.S)
    parts=[]; lines=[]
    for m in tok.finditer(sql):
        t=m.group(); parts.append(t)
        if t==';': lines.append(''.join(parts).strip().replace('\n',' '));parts=[]
    assert not ''.join(parts).strip()
    return '\n'.join(lines)+'\n'
setup='BEGIN;\nCREATE ROLE fixture_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;\nCREATE ROLE fixture_writer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;\nCREATE ROLE fixture_reviewer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;\nCREATE ROLE fixture_reconciler LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;\nALTER SCHEMA core62_authority_candidate OWNER TO fixture_owner;\nALTER TABLE core62_authority_candidate.plan_state OWNER TO fixture_owner;\nALTER TABLE core62_authority_candidate.reviews OWNER TO fixture_owner;\nALTER FUNCTION core62_authority_candidate.acquire(text,integer) OWNER TO fixture_owner;\nALTER FUNCTION core62_authority_candidate.heartbeat(text,bigint,integer) OWNER TO fixture_owner;\nALTER FUNCTION core62_authority_candidate.accept_result(text,text,text,bigint,bytea,bytea,text) OWNER TO fixture_owner;\nALTER FUNCTION core62_authority_candidate.record_review(text,text,text,bigint,bytea,bytea,text) OWNER TO fixture_owner;\nALTER FUNCTION core62_authority_candidate.reconcile(text,text,text,text,text,boolean) OWNER TO fixture_owner;\nALTER FUNCTION core62_authority_candidate.cancel_intent(text,text,text,boolean,boolean) OWNER TO fixture_owner;\nALTER FUNCTION core62_authority_candidate.finish(text) OWNER TO fixture_owner;\nALTER FUNCTION core62_authority_candidate.finish_no_run(text,text,text) OWNER TO fixture_owner;\nGRANT USAGE ON SCHEMA core62_authority_candidate TO fixture_writer,fixture_reviewer,fixture_reconciler;\nGRANT EXECUTE ON FUNCTION core62_authority_candidate.acquire(text,integer),core62_authority_candidate.heartbeat(text,bigint,integer),core62_authority_candidate.accept_result(text,text,text,bigint,bytea,bytea,text) TO fixture_writer;\nGRANT EXECUTE ON FUNCTION core62_authority_candidate.record_review(text,text,text,bigint,bytea,bytea,text) TO fixture_reviewer;\nGRANT EXECUTE ON FUNCTION core62_authority_candidate.reconcile(text,text,text,text,text,boolean),core62_authority_candidate.cancel_intent(text,text,text,boolean,boolean),core62_authority_candidate.finish(text),core62_authority_candidate.finish_no_run(text,text,text) TO fixture_reconciler;\nALTER TABLE core62_authority_candidate.dispatch_run_claims OWNER TO fixture_owner; ALTER TABLE core62_authority_candidate.dispatch_proof_claims OWNER TO fixture_owner; COMMIT;\n'
fixture="BEGIN;\nINSERT INTO core62_authority_candidate.plan_state(plan_id,reservation_owner,reservation_document,intent_id,dispatch_state,worker_role,reviewer_role,reconciler_role,worker_id,author_label,author_identity,reviewer_label,reviewer_identity)\nSELECT x,'owner-'||x,jsonb_build_object('id',x,'owner','owner-'||x,'scope','fixture','tasks',jsonb_build_array('test'),'status','active','started_at','fixture'),'intent-'||x,'prepared','fixture_writer','fixture_reviewer','fixture_reconciler','worker','writer','identity_w','reviewer','identity_r' FROM unnest(ARRAY['done','unknown','pending']) x;\nSET SESSION AUTHORIZATION fixture_reconciler;\nSELECT core62_authority_candidate.reconcile('done','intent-done','found','run-done','proof-done');\nSELECT core62_authority_candidate.reconcile('pending','intent-pending','found','run-pending','proof-pending');\nSELECT core62_authority_candidate.reconcile('unknown','intent-unknown','unknown',NULL,'proof-unknown');\nRESET SESSION AUTHORIZATION;\nSET SESSION AUTHORIZATION fixture_writer;\nSELECT core62_authority_candidate.acquire('done',120);\nSELECT core62_authority_candidate.acquire('pending',120);\nRESET SESSION AUTHORIZATION;\nSET SESSION AUTHORIZATION fixture_reviewer;\nSELECT core62_authority_candidate.record_review('done','intent-done','run-done',1,'artifact-done','receipt-done','ref-done');\nSELECT core62_authority_candidate.record_review('pending','intent-pending','run-pending',1,'artifact-pending','receipt-pending','ref-pending');\nRESET SESSION AUTHORIZATION;\nSET SESSION AUTHORIZATION fixture_writer;\nSELECT core62_authority_candidate.accept_result('done','intent-done','run-done',1,'artifact-done','receipt-done','ref-done');\nRESET SESSION AUTHORIZATION;\nCOMMIT;\n"
S='core62_authority_candidate'
schema_path=D/'full_state.sql'
if not schema_path.exists(): schema_path=D.parent/'final-sql/full_state.sql'
schema=schema_path.read_text()
assert hashlib.sha256(schema.encode()).hexdigest()=='e52590cf3705d3a50ada84136e7dc803cf8be04f455eca85cbebf1a5208cf28f'
module=(D/'atomic_migration.sql').read_text()
assert hashlib.sha256(module.encode()).hexdigest()=='70dae1518ff11ffc2bd10d7619b827fb419d0cf2bb7875c4088c68e3ad190df2'
helpers=['fixture_manifest(text)','fixture_validate_import(text,jsonb)','backfill_dispatch_claims(jsonb,text,text)','fixture_atomic_migrate(text,jsonb,text,text,jsonb)']
transfer=''.join(f'ALTER FUNCTION {S}.{h} OWNER TO fixture_owner;' for h in helpers)
role='SET SESSION AUTHORIZATION fixture_owner;'
reset='RESET SESSION AUTHORIZATION;'
with tempfile.TemporaryDirectory(prefix='core62-atomic-fixture-',dir='/tmp') as tmp:
    t=pathlib.Path(tmp); db=t/'db'
    run('initdb','-D',db,'-U','postgres','--no-locale','--encoding=UTF8','-A','trust')
    def pg(database,sql,expect=None):
        out=run('postgres','--single','-D',db,'-c','jit=off',database,sql=flatten(sql))
        errors=re.findall(r'(?:ERROR|FATAL|PANIC):[^\n]*',out)
        if expect:
            if not errors or expect not in errors[0] or any('current transaction is aborted' not in e for e in errors[1:]): raise AssertionError(out)
        elif errors: raise AssertionError(out)
        return out
    pg('postgres','CREATE DATABASE fixture_source; CREATE DATABASE fixture_target;')
    pg('fixture_source',schema+setup+module+transfer+fixture)
    pg('fixture_target',schema+re.sub(r'^CREATE ROLE .*?;\n','',setup,flags=re.M)+module+transfer)
    # Capture complete native source state before import, including separate history.
    # Native source has two positive claims; unknown is retained, committed+pending reviews.
    def querypin(query,name):
        p=t/name
        pg('fixture_source',f"SET TimeZone='UTC'; SET DateStyle='ISO, YMD'; COPY (SELECT {query}) TO '{p}' WITH(FORMAT csv);")
        with p.open() as f:return next(csv.reader(f))[0]
    src='fixture:frozen-source'
    manifest=querypin(f"{S}.fixture_manifest('{src}')::text",'manifest.csv')
    history=querypin(f"""(SELECT jsonb_agg(jsonb_build_object('plan_id',plan_id,'intent_id',intent_id,'run_ref',run_ref,'proof_ref',proof_ref) ORDER BY proof_ref COLLATE "C")::text FROM {S}.dispatch_proof_claims)""",'history.csv')
    hsha=hashlib.sha256(history.encode()).hexdigest()
    psha=querypin(f"""(SELECT encode(sha256(convert_to(jsonb_agg(to_jsonb(s) ORDER BY plan_id COLLATE "C")::text,'UTF8')),'hex') FROM {S}.plan_state s)""",'plansha.csv')
    assert json.loads(manifest)['reviews']==2 and len(json.loads(history))==2
    def sqltxt(s):return "'"+s.replace("'","''")+"'"
    def call(expected=manifest,hist=history,hpin=hsha,planpin=psha):
        return f"SELECT {S}.fixture_atomic_migrate({sqltxt(src)},{sqltxt(hist)}::jsonb,{sqltxt(hpin)},{sqltxt(planpin)},{sqltxt(expected)}::jsonb);"
    files=[t/'plan.bin',t/'review.bin']
    pg('fixture_source',''.join(f"COPY (SELECT * FROM {S}.{table} ORDER BY plan_id) TO '{file}' WITH(FORMAT binary);" for table,file in zip(['plan_state','reviews'],files)))
    pg('fixture_target',''.join(f"COPY {S}.{table} FROM '{file}' WITH(FORMAT binary);" for table,file in zip(['plan_state','reviews'],files)))
    def empty():
        pg('fixture_target',f"DO $$ BEGIN IF EXISTS(SELECT FROM {S}.dispatch_run_claims) OR EXISTS(SELECT FROM {S}.dispatch_proof_claims) THEN RAISE EXCEPTION 'partial registry committed'; END IF; END $$;")
    # Deliberate active target must fail before any mutation.
    pg('fixture_target',role+call()+reset,expect='active or unsafe migration target grants')
    empty()
    pg('fixture_target',f'REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA {S} FROM fixture_writer,fixture_reviewer,fixture_reconciler;')
    # source pin altered after successful backfill attempt: atomic statement MUST rollback both tables.
    bad=json.loads(manifest); bad['sha256']='0'*64
    pg('fixture_target',role+call(json.dumps(bad))+reset,expect='full-ledger pin mismatch')
    empty()
    # Same independent plan pin, corrupted / missing review ledger. Roll back actual target import mutation as well.
    pg('fixture_target','BEGIN;'+f"DELETE FROM {S}.reviews WHERE plan_id='done';"+role+call()+reset+'COMMIT;',expect='full-ledger pin mismatch')
    empty()
    pg('fixture_target',role+call(hpin='0'*64)+reset,expect='unverified manifest pin')
    empty()
    pg('fixture_target',role+call(planpin='0'*64)+reset,expect='source plan digest mismatch')
    empty()
    print('PASS wrong full pin/missing review/history pin/plan pin leaves registry empty')
    # Active target through NOINHERIT membership path. PUBLIC is also effectively reachable.
    pg('fixture_target',f"CREATE ROLE fixture_delegated NOLOGIN; GRANT EXECUTE ON FUNCTION {S}.acquire(text,integer) TO fixture_delegated; GRANT fixture_delegated TO fixture_writer;")
    pg('fixture_target',role+call()+reset,expect='active or unsafe migration target grants');empty()
    pg('fixture_target',f"REVOKE fixture_delegated FROM fixture_writer; GRANT EXECUTE ON FUNCTION {S}.acquire(text,integer) TO PUBLIC;")
    pg('fixture_target',role+call()+reset,expect='active or unsafe migration target grants');empty()
    pg('fixture_target',f"REVOKE EXECUTE ON FUNCTION {S}.acquire(text,integer) FROM PUBLIC;")
    # owner membership denies all migration even if no role currently assumes owner.
    pg('fixture_target','GRANT fixture_owner TO fixture_delegated;')
    pg('fixture_target',role+call()+reset,expect='dedicated fixture owner required');empty()
    pg('fixture_target','REVOKE fixture_owner FROM fixture_delegated;')
    print('PASS direct, inherited/PUBLIC execution and owner-membership denied')
    # Positive wrapper under explicit rollback keeps both registries empty, then real commit and reopen.
    out=pg('fixture_target','BEGIN;'+role+call()+reset+'ROLLBACK;')
    assert '"backfill_status": "backfilled"' in out and '"activate_authorized": false' in out;empty()
    out=pg('fixture_target',role+call()+reset)
    assert '"backfill_status": "backfilled"' in out
    out=pg('fixture_target',role+call()+reset)
    assert '"backfill_status": "exact"' in out and '"fixture_verified": true' in out and '"runtime_verified": false' in out
    # Distinct adverse follow-up: partial registry deletion, old full pin refuses repair.
    pg('fixture_target','BEGIN;'+f"DELETE FROM {S}.dispatch_proof_claims WHERE proof_ref='proof-done';"+role+call()+reset+'COMMIT;',expect='registry mismatch: HOLD')
    out=pg('fixture_target',role+call()+reset); assert '"backfill_status": "exact"' in out
    pg('fixture_target',f"SET SESSION AUTHORIZATION fixture_writer;{call()}{reset}",expect='permission denied for function')
    pg('fixture_target',f"SET SESSION AUTHORIZATION fixture_writer; SELECT {S}.accept_result('pending','intent-pending','run-pending',1,'artifact-pending','receipt-pending','ref-pending');{reset}",expect='permission denied for function')
    print('PASS rollback/commit/reopen exact ledger, partial registry refused, target inert')
    assert querypin(f"{S}.fixture_manifest('{src}')::text",'manifest-post.csv')==manifest
    print('PASS unchanged independently captured source')
    print('PASS_NATIVE_ATOMIC_MIGRATION_FIXTURE_ONLY')
