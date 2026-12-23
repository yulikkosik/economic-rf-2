-- Adapted from exact 0117 fixture; migration owner ACL; disposable native single-user only.
BEGIN;
CREATE ROLE fixture_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE fixture_writer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE fixture_reviewer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE fixture_reconciler LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
ALTER SCHEMA core62_authority_candidate OWNER TO fixture_owner;
ALTER TABLE core62_authority_candidate.plan_state OWNER TO fixture_owner;
ALTER TABLE core62_authority_candidate.reviews OWNER TO fixture_owner;
ALTER TABLE core62_authority_candidate.dispatch_run_claims OWNER TO fixture_owner;
ALTER TABLE core62_authority_candidate.dispatch_proof_claims OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.acquire(text,integer) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.heartbeat(text,bigint,integer) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.accept_result(text,text,text,bigint,bytea,bytea,text) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.record_review(text,text,text,bigint,bytea,bytea,text) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.reconcile(text,text,text,text,text,boolean) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.cancel_intent(text,text,text,boolean,boolean) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.finish(text) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.finish_no_run(text,text,text) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.fixture_manifest(text) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.fixture_validate_import(text,jsonb) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.backfill_dispatch_claims(jsonb,text,text) OWNER TO fixture_owner;
ALTER FUNCTION core62_authority_candidate.fixture_atomic_migrate(text,jsonb,text,text,jsonb) OWNER TO fixture_owner;
GRANT USAGE ON SCHEMA core62_authority_candidate TO fixture_writer,fixture_reviewer,fixture_reconciler;
GRANT EXECUTE ON FUNCTION core62_authority_candidate.acquire(text,integer),core62_authority_candidate.heartbeat(text,bigint,integer),core62_authority_candidate.accept_result(text,text,text,bigint,bytea,bytea,text) TO fixture_writer;
GRANT EXECUTE ON FUNCTION core62_authority_candidate.record_review(text,text,text,bigint,bytea,bytea,text) TO fixture_reviewer;
GRANT EXECUTE ON FUNCTION core62_authority_candidate.reconcile(text,text,text,text,text,boolean),core62_authority_candidate.cancel_intent(text,text,text,boolean,boolean),core62_authority_candidate.finish(text),core62_authority_candidate.finish_no_run(text,text,text) TO fixture_reconciler;
DO $$
DECLARE j record; principal text; allowed text[];
BEGIN
 IF (SELECT array_agg(c.relname::text ORDER BY c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='core62_authority_candidate' AND c.relkind IN ('r','p')) IS DISTINCT FROM ARRAY['dispatch_proof_claims','dispatch_run_claims','plan_state','reviews'] THEN RAISE EXCEPTION 'unexpected authority table set'; END IF;
 IF (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='core62_authority_candidate')<>12 THEN RAISE EXCEPTION 'unexpected function set'; END IF;
 IF (SELECT nspowner FROM pg_namespace WHERE nspname='core62_authority_candidate') IS DISTINCT FROM 'fixture_owner'::regrole::oid THEN RAISE EXCEPTION 'schema owner'; END IF;
 IF EXISTS(SELECT 1 FROM pg_namespace n CROSS JOIN LATERAL aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a WHERE n.nspname='core62_authority_candidate' AND a.grantee=0) THEN RAISE EXCEPTION 'PUBLIC schema grant'; END IF;
 FOR j IN SELECT c.oid,c.relname,c.relowner,c.relacl FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='core62_authority_candidate' AND c.relkind IN ('r','p') LOOP
   IF j.relowner<>'fixture_owner'::regrole OR EXISTS(SELECT 1 FROM aclexplode(coalesce(j.relacl,acldefault('r',j.relowner))) WHERE grantee=0) THEN RAISE EXCEPTION 'unsafe table owner/PUBLIC ACL %',j.relname; END IF;
 END LOOP;
 FOR j IN SELECT * FROM pg_roles WHERE rolname IN ('fixture_owner','fixture_writer','fixture_reviewer','fixture_reconciler') LOOP
   IF j.rolsuper OR j.rolcreatedb OR j.rolcreaterole OR j.rolreplication OR j.rolbypassrls OR j.rolinherit OR j.rolcanlogin=(j.rolname='fixture_owner') OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member=j.oid OR roleid=j.oid) THEN RAISE EXCEPTION 'unsafe role %',j.rolname; END IF;
 END LOOP;
 FOREACH principal IN ARRAY ARRAY['fixture_writer','fixture_reviewer','fixture_reconciler'] LOOP
   IF has_schema_privilege(principal,'core62_authority_candidate','CREATE') OR NOT has_schema_privilege(principal,'core62_authority_candidate','USAGE') THEN RAISE EXCEPTION 'schema ACL'; END IF;
   FOR j IN SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='core62_authority_candidate' AND c.relkind IN ('r','p') LOOP
     IF has_table_privilege(principal,j.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') OR has_any_column_privilege(principal,j.oid,'SELECT,INSERT,UPDATE,REFERENCES') THEN RAISE EXCEPTION 'table ACL'; END IF;
   END LOOP;
   allowed:=CASE principal WHEN 'fixture_writer' THEN ARRAY['acquire','heartbeat','accept_result'] WHEN 'fixture_reviewer' THEN ARRAY['record_review'] ELSE ARRAY['reconcile','cancel_intent','finish','finish_no_run'] END;
   FOR j IN SELECT p.oid,p.proname,p.prosecdef,p.proowner,p.proacl,p.proconfig FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='core62_authority_candidate' LOOP
     IF j.proowner<>'fixture_owner'::regrole OR j.prosecdef IS DISTINCT FROM (j.proname NOT IN ('fixture_manifest','fixture_validate_import','backfill_dispatch_claims','fixture_atomic_migrate')) OR NOT ('search_path=pg_catalog, pg_temp'=ANY(coalesce(j.proconfig,ARRAY[]::text[]))) OR EXISTS(SELECT 1 FROM aclexplode(coalesce(j.proacl,acldefault('f',j.proowner))) WHERE grantee=0) OR has_function_privilege(principal,j.oid,'EXECUTE')<>(j.proname=ANY(allowed)) THEN RAISE EXCEPTION 'function ACL %',j.proname; END IF;
   END LOOP;
 END LOOP;
END $$;
INSERT INTO core62_authority_candidate.plan_state(plan_id,reservation_owner,reservation_document,intent_id,dispatch_state,worker_role,reviewer_role,reconciler_role,worker_id,author_label,author_identity,reviewer_label,reviewer_identity)
VALUES('plan','owner','{"id":"plan","owner":"owner","scope":"fixture","tasks":["test"],"status":"active","started_at":"fixture"}','intent','prepared','fixture_writer','fixture_reviewer','fixture_reconciler','worker','writer','identity_w','reviewer','identity_r');
SET SESSION AUTHORIZATION fixture_writer;
DO $$ BEGIN
 BEGIN PERFORM core62_authority_candidate.fixture_manifest('fixture:test'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_validate_import('fixture:test','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.backfill_dispatch_claims('[]'::jsonb,'x','x'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_atomic_migrate('fixture:test','[]'::jsonb,'x','x','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
DO $$ DECLARE tab text; BEGIN
 FOREACH tab IN ARRAY ARRAY['dispatch_run_claims','dispatch_proof_claims','plan_state','reviews'] LOOP
   BEGIN EXECUTE format('SELECT * FROM core62_authority_candidate.%I',tab); RAISE EXCEPTION 'direct claim read allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
   BEGIN EXECUTE format('INSERT INTO core62_authority_candidate.%I SELECT * FROM core62_authority_candidate.%I WHERE false',tab,tab); RAISE EXCEPTION 'direct claim insert allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
   BEGIN EXECUTE format('UPDATE core62_authority_candidate.%I SET plan_id=plan_id WHERE false',tab); RAISE EXCEPTION 'direct claim update allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
   BEGIN EXECUTE format('DELETE FROM core62_authority_candidate.%I WHERE false',tab); RAISE EXCEPTION 'direct claim delete allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 END LOOP;
END $$;
DO $$ BEGIN
 BEGIN PERFORM result FROM core62_authority_candidate.plan_state; RAISE EXCEPTION 'direct select allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN UPDATE core62_authority_candidate.plan_state SET fence=7; RAISE EXCEPTION 'direct update allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN EXECUTE 'SET ROLE fixture_owner'; RAISE EXCEPTION 'owner assumption allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN EXECUTE 'SET ROLE fixture_reviewer'; RAISE EXCEPTION 'reviewer assumption allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.record_review('plan','intent','run',1,'artifact','receipt','ref'); RAISE EXCEPTION 'review allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_reviewer;
DO $$ BEGIN
 BEGIN PERFORM core62_authority_candidate.fixture_manifest('fixture:test'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_validate_import('fixture:test','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.backfill_dispatch_claims('[]'::jsonb,'x','x'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_atomic_migrate('fixture:test','[]'::jsonb,'x','x','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
DO $$ DECLARE tab text; BEGIN
 FOREACH tab IN ARRAY ARRAY['dispatch_run_claims','dispatch_proof_claims','plan_state','reviews'] LOOP
   BEGIN EXECUTE format('SELECT * FROM core62_authority_candidate.%I',tab); RAISE EXCEPTION 'direct claim read allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
   BEGIN EXECUTE format('INSERT INTO core62_authority_candidate.%I SELECT * FROM core62_authority_candidate.%I WHERE false',tab,tab); RAISE EXCEPTION 'direct claim insert allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
   BEGIN EXECUTE format('UPDATE core62_authority_candidate.%I SET plan_id=plan_id WHERE false',tab); RAISE EXCEPTION 'direct claim update allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
   BEGIN EXECUTE format('DELETE FROM core62_authority_candidate.%I WHERE false',tab); RAISE EXCEPTION 'direct claim delete allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 END LOOP;
END $$;
DO $$ BEGIN
 BEGIN PERFORM * FROM core62_authority_candidate.reviews; RAISE EXCEPTION 'direct reviews read allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.accept_result('plan','intent','run',1,'artifact','receipt','ref'); RAISE EXCEPTION 'writer accepted'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_reconciler;
DO $$ BEGIN
 BEGIN PERFORM core62_authority_candidate.fixture_manifest('fixture:test'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_validate_import('fixture:test','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.backfill_dispatch_claims('[]'::jsonb,'x','x'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_atomic_migrate('fixture:test','[]'::jsonb,'x','x','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
DO $$ DECLARE tab text; BEGIN
 FOREACH tab IN ARRAY ARRAY['dispatch_run_claims','dispatch_proof_claims','plan_state','reviews'] LOOP
   BEGIN EXECUTE format('SELECT * FROM core62_authority_candidate.%I',tab); RAISE EXCEPTION 'direct claim read allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
   BEGIN EXECUTE format('INSERT INTO core62_authority_candidate.%I SELECT * FROM core62_authority_candidate.%I WHERE false',tab,tab); RAISE EXCEPTION 'direct claim insert allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
   BEGIN EXECUTE format('UPDATE core62_authority_candidate.%I SET plan_id=plan_id WHERE false',tab); RAISE EXCEPTION 'direct claim update allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
   BEGIN EXECUTE format('DELETE FROM core62_authority_candidate.%I WHERE false',tab); RAISE EXCEPTION 'direct claim delete allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 END LOOP;
END $$;
SELECT core62_authority_candidate.reconcile('plan','intent','found','run','proof');
DO $$ BEGIN
 BEGIN PERFORM core62_authority_candidate.acquire('plan',60); RAISE EXCEPTION 'reconciler acquired'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_writer;
DO $$ BEGIN
 BEGIN PERFORM core62_authority_candidate.fixture_manifest('fixture:test'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_validate_import('fixture:test','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.backfill_dispatch_claims('[]'::jsonb,'x','x'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_atomic_migrate('fixture:test','[]'::jsonb,'x','x','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
SELECT core62_authority_candidate.acquire('plan',120);
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_reviewer;
DO $$ BEGIN
 BEGIN PERFORM core62_authority_candidate.fixture_manifest('fixture:test'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_validate_import('fixture:test','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.backfill_dispatch_claims('[]'::jsonb,'x','x'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_atomic_migrate('fixture:test','[]'::jsonb,'x','x','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
SELECT core62_authority_candidate.record_review('plan','intent','run',1,'artifact','receipt','ref');
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_writer;
DO $$ BEGIN
 BEGIN PERFORM core62_authority_candidate.fixture_manifest('fixture:test'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_validate_import('fixture:test','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.backfill_dispatch_claims('[]'::jsonb,'x','x'); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN PERFORM core62_authority_candidate.fixture_atomic_migrate('fixture:test','[]'::jsonb,'x','x','{}'::jsonb); RAISE EXCEPTION 'migration helper execution allowed'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
DO $$ DECLARE r jsonb; BEGIN
 r:=core62_authority_candidate.accept_result('plan','intent','run',1,'artifact','receipt','ref');
 IF (SELECT count(*) FROM jsonb_object_keys(r))<>11 OR r->>'author_identity'<>'identity_w' OR r->>'reviewer_identity'<>'identity_r' THEN RAISE EXCEPTION 'result identity mismatch'; END IF;
END $$;
SET SESSION AUTHORIZATION postgres;
DO $$ BEGIN
 IF (SELECT count(*) FROM core62_authority_candidate.dispatch_run_claims WHERE run_ref='run' AND plan_id='plan' AND intent_id='intent')<>1 OR
 (SELECT count(*) FROM core62_authority_candidate.dispatch_proof_claims WHERE proof_ref='proof' AND run_ref='run' AND plan_id='plan' AND intent_id='intent')<>1
 OR (SELECT count(*) FROM core62_authority_candidate.plan_state WHERE plan_id='plan' AND result IS NOT NULL)<>1 THEN RAISE EXCEPTION 'native claim/result binding mismatch'; END IF;
END $$;
SET SESSION AUTHORIZATION fixture_owner;
SET TimeZone='UTC';
SET DateStyle='ISO, YMD';
DO $$ DECLARE m jsonb; h jsonb; hs text; ps text; BEGIN
 m:=core62_authority_candidate.fixture_manifest('fixture:acl');
 IF m->>'plans' <> '1' OR m->>'reviews' <> '1' OR m->>'runs' <> '1' OR m->>'proofs' <> '1' THEN RAISE EXCEPTION 'owner manifest mismatch'; END IF;
 -- Owner may perform offline validation. Inputs created here only test the role and
 -- are not a production source pin. Independent pin tests live in migration suite.
 IF (core62_authority_candidate.fixture_validate_import('fixture:acl',m)->>'fixture_verified') IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'owner validator denied'; END IF;
 h:='[{"plan_id":"plan","intent_id":"intent","run_ref":"run","proof_ref":"proof"}]'::jsonb;
 hs:=encode(sha256(convert_to(h::text,'UTF8')),'hex');
 ps:=(SELECT encode(sha256(convert_to(COALESCE(jsonb_agg(to_jsonb(s) ORDER BY s.plan_id COLLATE "C"),'[]'::jsonb)::text,'UTF8')),'hex') FROM core62_authority_candidate.plan_state s);
 BEGIN
   PERFORM core62_authority_candidate.fixture_atomic_migrate('fixture:acl',h,hs,ps,m);
   -- The actual live runtime grants are still present, so owner must HOLD.
   RAISE EXCEPTION 'migration with runtime execute allowed';
 EXCEPTION WHEN SQLSTATE '55000' OR insufficient_privilege THEN NULL; END;
END $$;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA core62_authority_candidate FROM fixture_writer,fixture_reviewer,fixture_reconciler;
SET TimeZone='UTC';
SET DateStyle='ISO, YMD';
DO $$ DECLARE m jsonb; h jsonb; hs text; ps text; r jsonb; BEGIN
 m:=core62_authority_candidate.fixture_manifest('fixture:acl');
 h:='[{"plan_id":"plan","intent_id":"intent","run_ref":"run","proof_ref":"proof"}]'::jsonb;
 hs:=encode(sha256(convert_to(h::text,'UTF8')),'hex');
 ps:=(SELECT encode(sha256(convert_to(COALESCE(jsonb_agg(to_jsonb(s) ORDER BY s.plan_id COLLATE "C"),'[]'::jsonb)::text,'UTF8')),'hex') FROM core62_authority_candidate.plan_state s);
 r:=core62_authority_candidate.fixture_atomic_migrate('fixture:acl',h,hs,ps,m);
 IF r->'fixture_verified' IS DISTINCT FROM 'true'::jsonb OR r->'activate_authorized' IS DISTINCT FROM 'false'::jsonb OR r->'runtime_verified' IS DISTINCT FROM 'false'::jsonb OR r->>'backfill_status' IS DISTINCT FROM 'exact' THEN RAISE EXCEPTION 'offline fixture owner migration result'; END IF;
END $$;
SET SESSION AUTHORIZATION postgres;
ROLLBACK;
-- full_state.sql installation remains in the disposable cluster; destroy fixture instance after test.
