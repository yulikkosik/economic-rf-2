-- Offline migration candidate only. Must run in the same transaction as
-- import validation, with independently authenticated complete source pins.
-- No role grants, activation, history repair, or source state mutation.
CREATE FUNCTION core62_authority_candidate.backfill_dispatch_claims(
 p_manifest jsonb,p_manifest_sha text,p_plan_sha text
) RETURNS text
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,pg_temp
SET TimeZone='UTC' SET DateStyle='ISO, YMD' AS $$
DECLARE
 actual_plan_sha text;
BEGIN
 -- Pin exact PostgreSQL canonical jsonb text in the independent source export.
 IF jsonb_typeof(p_manifest) IS DISTINCT FROM 'array'
 OR p_manifest_sha IS NULL OR p_manifest_sha !~ '^[0-9a-f]{64}$'
 OR p_plan_sha IS NULL OR p_plan_sha !~ '^[0-9a-f]{64}$'
 OR encode(sha256(convert_to(p_manifest::text,'UTF8')),'hex') IS DISTINCT FROM p_manifest_sha THEN
   RAISE EXCEPTION 'unverified manifest pin' USING ERRCODE='22023';
 END IF;
 -- Serialize against every plan mutation and registry claim before inspecting.
 LOCK TABLE core62_authority_candidate.plan_state,
            core62_authority_candidate.dispatch_run_claims,
            core62_authority_candidate.dispatch_proof_claims IN ACCESS EXCLUSIVE MODE;
 SELECT encode(sha256(convert_to(COALESCE(jsonb_agg(to_jsonb(s) ORDER BY s.plan_id COLLATE "C"),'[]'::jsonb)::text,'UTF8')),'hex')
 INTO actual_plan_sha FROM core62_authority_candidate.plan_state s;
 IF actual_plan_sha IS DISTINCT FROM p_plan_sha THEN
   RAISE EXCEPTION 'source plan digest mismatch' USING ERRCODE='22023';
 END IF;
 -- Manifest exact closed shape; every positive observation must belong to
 -- a known scoped historical plan in a state compatible with positive evidence.
 IF EXISTS(
 SELECT 1 FROM jsonb_array_elements(p_manifest) m
 LEFT JOIN core62_authority_candidate.plan_state s
   ON s.plan_id=m->>'plan_id' AND s.intent_id=m->>'intent_id'
 WHERE jsonb_typeof(m) IS DISTINCT FROM 'object'
 OR NOT (m ?& ARRAY['plan_id','intent_id','run_ref','proof_ref'])
 OR (m - ARRAY['plan_id','intent_id','run_ref','proof_ref']) <> '{}'::jsonb
 OR jsonb_typeof(m->'plan_id') IS DISTINCT FROM 'string'
 OR jsonb_typeof(m->'intent_id') IS DISTINCT FROM 'string'
 OR jsonb_typeof(m->'run_ref') IS DISTINCT FROM 'string'
 OR jsonb_typeof(m->'proof_ref') IS DISTINCT FROM 'string'
 OR btrim(m->>'run_ref')='' OR btrim(m->>'proof_ref')=''
 OR s.plan_id IS NULL OR s.dispatch_state NOT IN ('dispatched','blocked')
 ) THEN RAISE EXCEPTION 'unbound or malformed positive receipt' USING ERRCODE='22023'; END IF;
 -- Require no duplicate manifest rows. Distinct proofs for a run are legal.
 IF (SELECT count(*) FROM jsonb_array_elements(p_manifest))
 <> (SELECT count(DISTINCT m) FROM jsonb_array_elements(p_manifest) m)
 THEN RAISE EXCEPTION 'duplicate manifest row' USING ERRCODE='22023'; END IF;
 -- Original schema does not constrain dispatch_proof when blocked. Validate
 -- before deriving the positives. In particular do not infer claims from run_ref alone.
 IF EXISTS(SELECT 1 FROM core62_authority_candidate.plan_state s
 WHERE ((s.run_ref IS NULL) <> (s.dispatch_proof IS NULL))
 OR (s.run_ref IS NOT NULL AND (
      s.dispatch_state NOT IN ('dispatched','blocked')
      OR jsonb_typeof(s.dispatch_proof) IS DISTINCT FROM 'object'
      OR NOT(s.dispatch_proof ?& ARRAY['run_ref','intent_id','proof_ref','observed_at'])
      OR (s.dispatch_proof - ARRAY['run_ref','intent_id','proof_ref','observed_at']) <> '{}'::jsonb
      OR jsonb_typeof(s.dispatch_proof->'run_ref') IS DISTINCT FROM 'string'
      OR jsonb_typeof(s.dispatch_proof->'intent_id') IS DISTINCT FROM 'string'
      OR jsonb_typeof(s.dispatch_proof->'proof_ref') IS DISTINCT FROM 'string'
      OR jsonb_typeof(s.dispatch_proof->'observed_at') IS DISTINCT FROM 'string'
      OR s.dispatch_proof->>'run_ref' IS DISTINCT FROM s.run_ref
      OR s.dispatch_proof->>'intent_id' IS DISTINCT FROM s.intent_id
      OR btrim(s.run_ref)='' OR btrim(s.dispatch_proof->>'proof_ref')=''
      OR btrim(s.dispatch_proof->>'observed_at')=''
      OR NOT pg_input_is_valid(s.dispatch_proof->>'observed_at','timestamp with time zone')
      OR lower(s.dispatch_proof->>'observed_at') IN ('infinity','-infinity')
 ))
 OR (s.dispatch_state='dispatched' AND s.run_ref IS NULL)
 OR (s.dispatch_state<>'blocked' AND s.conflict_evidence<>'[]'::jsonb)
 ) THEN RAISE EXCEPTION 'incomplete historical dispatch proof' USING ERRCODE='22023'; END IF;
 IF EXISTS(SELECT 1 FROM core62_authority_candidate.plan_state s
 CROSS JOIN LATERAL jsonb_array_elements(s.conflict_evidence) e
 WHERE jsonb_typeof(e) IS DISTINCT FROM 'object'
 OR NOT(e ?& ARRAY['observation','run_ref','proof_ref','observed_at'])
 OR (e - ARRAY['observation','run_ref','proof_ref','observed_at']) <> '{}'::jsonb
 OR jsonb_typeof(e->'observation') IS DISTINCT FROM 'string'
 OR e->>'observation' NOT IN ('found','not_found','unknown')
 OR jsonb_typeof(e->'proof_ref') IS DISTINCT FROM 'string'
 OR btrim(e->>'proof_ref')=''
 OR jsonb_typeof(e->'observed_at') IS DISTINCT FROM 'string' OR btrim(e->>'observed_at')=''
 OR NOT pg_input_is_valid(e->>'observed_at','timestamp with time zone') OR lower(e->>'observed_at') IN ('infinity','-infinity')
 OR (e->>'observation'='found' AND (jsonb_typeof(e->'run_ref') IS DISTINCT FROM 'string' OR btrim(e->>'run_ref')=''))
 OR (e->>'observation'<>'found' AND e->'run_ref' IS DISTINCT FROM 'null'::jsonb)
 ) THEN RAISE EXCEPTION 'malformed historical conflict evidence' USING ERRCODE='22023'; END IF;
 -- Every observable positive must be in the independently complete manifest.
 -- The converse is not inferred: an accepted same-run follow-up proof used
 -- to be discarded by the old schema, but manifest pins must preserve it.
 IF EXISTS(
 SELECT 1 FROM (
 SELECT jsonb_build_object('plan_id',s.plan_id,'intent_id',s.intent_id,'run_ref',s.run_ref,'proof_ref',s.dispatch_proof->>'proof_ref') AS m
 FROM core62_authority_candidate.plan_state s WHERE s.run_ref IS NOT NULL
 UNION
 SELECT jsonb_build_object('plan_id',s.plan_id,'intent_id',s.intent_id,'run_ref',e->>'run_ref','proof_ref',e->>'proof_ref')
 FROM core62_authority_candidate.plan_state s CROSS JOIN LATERAL jsonb_array_elements(s.conflict_evidence) e
 WHERE e->>'observation'='found'
 ) observed WHERE NOT(p_manifest @> jsonb_build_array(observed.m))
 ) THEN RAISE EXCEPTION 'historical positive absent from manifest' USING ERRCODE='22023'; END IF;
 -- Extra manifest positives may reserve a proof for an already observed run
 -- and scoped intent, but never introduce an entirely unobserved run.
 IF EXISTS(
 SELECT 1 FROM jsonb_array_elements(p_manifest) m
 JOIN core62_authority_candidate.plan_state s ON s.plan_id=m->>'plan_id'
 WHERE s.run_ref IS DISTINCT FROM m->>'run_ref'
 AND NOT EXISTS(SELECT FROM jsonb_array_elements(s.conflict_evidence) e WHERE e->>'observation'='found' AND e->>'run_ref'=m->>'run_ref')
 ) THEN RAISE EXCEPTION 'manifest run lacks source history' USING ERRCODE='22023'; END IF;
 -- Prior chronological authority may be unrecoverable for cross-plan collisions.
 -- Hold whole import instead of choosing an owner or deleting evidence.
 IF EXISTS(SELECT FROM jsonb_array_elements(p_manifest) m GROUP BY m->>'run_ref'
 HAVING count(DISTINCT (m->>'plan_id',m->>'intent_id'))>1)
 OR EXISTS(SELECT FROM jsonb_array_elements(p_manifest) m GROUP BY m->>'proof_ref'
 HAVING count(DISTINCT (m->>'plan_id',m->>'intent_id',m->>'run_ref'))>1)
 THEN RAISE EXCEPTION 'historical run or proof collision: HOLD' USING ERRCODE='55000'; END IF;
 -- Only fresh empty registry or already exact registry is acceptable.
 IF EXISTS (SELECT FROM core62_authority_candidate.dispatch_run_claims)
 OR EXISTS (SELECT FROM core62_authority_candidate.dispatch_proof_claims) THEN
   IF EXISTS(
   (SELECT run_ref,plan_id,intent_id FROM core62_authority_candidate.dispatch_run_claims
    EXCEPT SELECT m->>'run_ref',m->>'plan_id',m->>'intent_id' FROM jsonb_array_elements(p_manifest) m)
   UNION ALL
   (SELECT m->>'run_ref',m->>'plan_id',m->>'intent_id' FROM jsonb_array_elements(p_manifest) m
    EXCEPT SELECT run_ref,plan_id,intent_id FROM core62_authority_candidate.dispatch_run_claims)
   ) OR EXISTS(
   (SELECT proof_ref,plan_id,intent_id,run_ref FROM core62_authority_candidate.dispatch_proof_claims
    EXCEPT SELECT m->>'proof_ref',m->>'plan_id',m->>'intent_id',m->>'run_ref' FROM jsonb_array_elements(p_manifest) m)
   UNION ALL
   (SELECT m->>'proof_ref',m->>'plan_id',m->>'intent_id',m->>'run_ref' FROM jsonb_array_elements(p_manifest) m
    EXCEPT SELECT proof_ref,plan_id,intent_id,run_ref FROM core62_authority_candidate.dispatch_proof_claims)
   ) THEN RAISE EXCEPTION 'registry mismatch: HOLD' USING ERRCODE='55000'; END IF;
   RETURN 'exact';
 END IF;
 INSERT INTO core62_authority_candidate.dispatch_run_claims
 SELECT DISTINCT m->>'run_ref',m->>'plan_id',m->>'intent_id' FROM jsonb_array_elements(p_manifest) m;
 INSERT INTO core62_authority_candidate.dispatch_proof_claims
 SELECT m->>'proof_ref',m->>'plan_id',m->>'intent_id',m->>'run_ref' FROM jsonb_array_elements(p_manifest) m;
 RETURN 'backfilled';
END $$;
REVOKE ALL ON FUNCTION core62_authority_candidate.backfill_dispatch_claims(jsonb,text,text) FROM PUBLIC;
-- Offline disposable fixture import gate. Never authorizes activation.
-- Caller pins a manifest from independently captured, frozen source BEFORE import.
CREATE FUNCTION core62_authority_candidate.fixture_manifest(p_source text)
RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp
SET timezone='UTC' SET datestyle='ISO, YMD' AS $$
DECLARE a jsonb; b jsonb; c jsonb; d jsonb; payload jsonb;
BEGIN
 IF p_source IS NULL OR p_source !~ '^fixture:[a-zA-Z0-9_-]+$' THEN
   RAISE EXCEPTION 'fixture source identity required' USING ERRCODE='22023';
 END IF;
 LOCK TABLE core62_authority_candidate.plan_state,core62_authority_candidate.reviews,
 core62_authority_candidate.dispatch_run_claims,core62_authority_candidate.dispatch_proof_claims IN SHARE MODE;
 SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY plan_id COLLATE "C"),'[]') INTO a FROM core62_authority_candidate.plan_state x;
 SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY plan_id COLLATE "C"),'[]') INTO b FROM core62_authority_candidate.reviews x;
 SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY run_ref COLLATE "C"),'[]') INTO c FROM core62_authority_candidate.dispatch_run_claims x;
 SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY proof_ref COLLATE "C"),'[]') INTO d FROM core62_authority_candidate.dispatch_proof_claims x;
 payload:=jsonb_build_object('source',p_source,'plans',a,'reviews',b,'runs',c,'proofs',d);
 RETURN jsonb_build_object('format','fixture-full-ledger-v1','source',p_source,
  'plans',jsonb_array_length(a),'reviews',jsonb_array_length(b),'runs',jsonb_array_length(c),'proofs',jsonb_array_length(d),
  'sha256',encode(sha256(convert_to(payload::text,'UTF8')),'hex'));
END $$;

CREATE FUNCTION core62_authority_candidate.fixture_validate_import(p_source text,p_expected jsonb)
RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE actual jsonb;
BEGIN
 -- The caller MUST run in same transaction as the import. Table locks exclude
 -- concurrent writes while checking the exact independently pinned full ledger.
 LOCK TABLE core62_authority_candidate.plan_state,core62_authority_candidate.reviews,
 core62_authority_candidate.dispatch_run_claims,core62_authority_candidate.dispatch_proof_claims IN SHARE MODE;
 actual:=core62_authority_candidate.fixture_manifest(p_source);
 IF actual IS DISTINCT FROM p_expected THEN
   RAISE EXCEPTION 'full-ledger pin mismatch' USING ERRCODE='55000';
 END IF;
 -- All existing reviews: exact owner/intent/run/fence and positive dispatch binding.
 IF EXISTS(SELECT 1 FROM core62_authority_candidate.reviews r
 JOIN core62_authority_candidate.plan_state p USING(plan_id)
 WHERE (r.intent_id,r.run_ref,r.fence,r.reviewer_role) IS DISTINCT FROM
       (p.intent_id,p.run_ref,p.fence,p.reviewer_role)
 OR p.expires_at IS NULL OR r.reviewed_at>=p.expires_at
 OR r.reviewer_role=p.worker_role) THEN
   RAISE EXCEPTION 'orphan or mismatched review' USING ERRCODE='55000';
 END IF;
 -- All 11 fields must bind exactly, no extra keys or coercion.
 IF EXISTS(SELECT 1 FROM core62_authority_candidate.plan_state p
 LEFT JOIN core62_authority_candidate.reviews r USING(plan_id)
 WHERE p.result IS NOT NULL AND (r.plan_id IS NULL OR
 p.admitted_at IS NULL OR p.admitted_at<r.reviewed_at OR
 p.result IS DISTINCT FROM jsonb_build_object('result_ref',p.run_ref,
  'author',p.author_label,'reviewer',p.reviewer_label,'fence',p.fence,
  'worker_id',p.worker_id,'author_identity',p.author_identity,'reviewer_identity',p.reviewer_identity,
  'content_sha256',r.content_sha256,'review_evidence_ref',r.review_evidence_ref,
  'review_evidence_sha256',r.review_evidence_sha256,'intent_id',p.intent_id))) THEN
   RAISE EXCEPTION 'result evidence mismatch' USING ERRCODE='55000';
 END IF;
 IF EXISTS(SELECT 1 FROM core62_authority_candidate.plan_state p
 WHERE (p.closure_reason='accepted_result' AND p.result IS NULL)
 OR (p.closure_reason='verified_no_run' AND (p.result IS NOT NULL OR p.run_ref IS NOT NULL
 OR p.cancellation_proof_ref IS NULL OR p.no_run_proof->>'kind' IS DISTINCT FROM 'authoritative_no_run'))) THEN
   RAISE EXCEPTION 'invalid terminal closure evidence' USING ERRCODE='55000';
 END IF;
 -- Registry rows must reference a real exact plan/intent. Collision claims
 -- deliberately may belong to different plans; require run existence only.
 IF EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_run_claims q
 JOIN core62_authority_candidate.plan_state p USING(plan_id) WHERE q.intent_id<>p.intent_id)
 OR EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_proof_claims q
 JOIN core62_authority_candidate.plan_state p USING(plan_id)
 WHERE q.intent_id<>p.intent_id OR NOT EXISTS(
 SELECT 1 FROM core62_authority_candidate.dispatch_run_claims r WHERE r.run_ref=q.run_ref)) THEN
   RAISE EXCEPTION 'invalid registry binding' USING ERRCODE='55000';
 END IF;
 -- A previously admitted dispatch (even later blocked) must retain exact
 -- owner claims. Positive contradictory observations require a durable claim
 -- for each reference, but do not rewrite the first claimant.
 IF EXISTS(SELECT 1 FROM core62_authority_candidate.plan_state p
 WHERE (p.dispatch_state='dispatched' OR p.run_ref IS NOT NULL OR p.result IS NOT NULL)
 AND NOT EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_run_claims r
 JOIN core62_authority_candidate.dispatch_proof_claims q
 ON (q.plan_id,q.intent_id,q.run_ref)=(r.plan_id,r.intent_id,r.run_ref)
 WHERE (r.plan_id,r.intent_id,r.run_ref)=(p.plan_id,p.intent_id,p.run_ref)
 AND q.proof_ref=p.dispatch_proof->>'proof_ref'))
 OR EXISTS(SELECT 1 FROM core62_authority_candidate.plan_state p
 CROSS JOIN LATERAL jsonb_array_elements(p.conflict_evidence) e
 WHERE jsonb_typeof(e)<>'object' OR e->>'observation' IS NULL OR
 e->>'observation' NOT IN ('found','unknown','not_found') OR e->>'proof_ref' IS NULL
 OR btrim(e->>'proof_ref')='' OR e->>'observed_at' IS NULL OR
 (e->>'observation'='found' AND (e->>'run_ref' IS NULL OR NOT EXISTS(
  SELECT 1 FROM core62_authority_candidate.dispatch_run_claims r WHERE r.run_ref=e->>'run_ref')
 OR NOT EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_proof_claims q WHERE q.proof_ref=e->>'proof_ref')))) THEN
   RAISE EXCEPTION 'missing durable dispatch evidence' USING ERRCODE='55000';
 END IF;
 RETURN jsonb_build_object('fixture_verified',true,'activate_authorized',false,'runtime_verified',false,'manifest',actual);
END $$;
REVOKE ALL ON FUNCTION core62_authority_candidate.fixture_manifest(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION core62_authority_candidate.fixture_validate_import(text,jsonb) FROM PUBLIC;

-- Fixture owner only. Do not expose as a production migration or activation API.
-- Trusted caller supplies two independent frozen pins: historical positives and
-- full expected ledger after backfill. Exact plan pin binds the pre-backfill state.
-- A thrown exception aborts both backfill and validation as one statement.
CREATE FUNCTION core62_authority_candidate.fixture_atomic_migrate(
 p_source text,p_history jsonb,p_history_sha text,p_plan_sha text,p_expected jsonb
) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,pg_temp SET TimeZone='UTC' SET DateStyle='ISO, YMD' AS $$
DECLARE outcome text; verified jsonb; owner_oid oid;
BEGIN
 SELECT oid INTO owner_oid FROM pg_roles WHERE rolname=session_user AND NOT rolcanlogin
 AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication
 AND NOT rolbypassrls AND NOT rolinherit;
 IF owner_oid IS NULL OR current_user IS DISTINCT FROM session_user
 OR EXISTS(SELECT 1 FROM pg_auth_members WHERE roleid=owner_oid OR member=owner_oid)
 OR (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
     WHERE n.nspname='core62_authority_candidate' AND c.relkind='r'
     AND c.relname IN ('plan_state','reviews','dispatch_run_claims','dispatch_proof_claims')
     AND c.relowner=owner_oid)<>4 THEN
   RAISE EXCEPTION 'dedicated fixture owner required' USING ERRCODE='42501';
 END IF;

 -- One consistent lock order protects all four tables for the entire operation.
 LOCK TABLE core62_authority_candidate.plan_state,core62_authority_candidate.reviews,
 core62_authority_candidate.dispatch_run_claims,core62_authority_candidate.dispatch_proof_claims
 IN ACCESS EXCLUSIVE MODE;
 -- Migration is not activation. Check every referenced runtime principal and
 -- every role it may assume, even NOINHERIT membership. No direct writes,
 -- runtime EXECUTE, or schema CREATE; do not silently change grants.
 IF EXISTS(SELECT 1 FROM core62_authority_candidate.plan_state s
 CROSS JOIN LATERAL unnest(ARRAY[s.worker_role,s.reviewer_role,s.reconciler_role]) AS x(role_name)
 LEFT JOIN pg_roles r ON r.rolname=x.role_name
 WHERE r.oid IS NULL OR r.oid=owner_oid OR r.rolsuper OR r.rolcreaterole
 OR r.rolcreatedb OR r.rolreplication OR r.rolbypassrls)
 OR (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
 WHERE n.nspname='core62_authority_candidate'
 AND p.proname IN ('acquire','heartbeat','accept_result','record_review','reconcile','cancel_intent','finish','finish_no_run'))<>8
 OR EXISTS (
 WITH runtime_roles AS (
 SELECT DISTINCT r.oid FROM core62_authority_candidate.plan_state s
 CROSS JOIN LATERAL unnest(ARRAY[s.worker_role,s.reviewer_role,s.reconciler_role]) AS x(role_name)
 JOIN pg_roles r ON r.rolname=x.role_name
 ), reachable_roles AS (
 SELECT DISTINCT r.oid,r.rolsuper,r.rolcreaterole,r.rolcreatedb,r.rolreplication,r.rolbypassrls
 FROM runtime_roles a CROSS JOIN pg_roles r WHERE pg_has_role(a.oid,r.oid,'MEMBER')
 )
 SELECT 1 FROM reachable_roles r
 WHERE r.oid=owner_oid OR r.rolsuper OR r.rolcreaterole OR r.rolcreatedb
 OR r.rolreplication OR r.rolbypassrls
 OR has_schema_privilege(r.oid,'core62_authority_candidate','CREATE')
 OR EXISTS(SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
 WHERE n.nspname='core62_authority_candidate' AND has_function_privilege(r.oid,p.oid,'EXECUTE'))
 OR EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE n.nspname='core62_authority_candidate' AND c.relkind IN ('r','p')
 AND (has_table_privilege(r.oid,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
 OR has_any_column_privilege(r.oid,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
 ) THEN RAISE EXCEPTION 'active or unsafe migration target grants: HOLD' USING ERRCODE='42501'; END IF;

 outcome:=core62_authority_candidate.backfill_dispatch_claims(p_history,p_history_sha,p_plan_sha);
 verified:=core62_authority_candidate.fixture_validate_import(p_source,p_expected);
 IF outcome NOT IN ('backfilled','exact') OR verified->'fixture_verified' IS DISTINCT FROM 'true'::jsonb
 OR verified->'activate_authorized' IS DISTINCT FROM 'false'::jsonb
 OR verified->'runtime_verified' IS DISTINCT FROM 'false'::jsonb THEN
   RAISE EXCEPTION 'invalid migration outcome: HOLD' USING ERRCODE='55000';
 END IF;
 RETURN verified||jsonb_build_object('backfill_status',outcome);
END $$;
REVOKE ALL ON FUNCTION core62_authority_candidate.fixture_atomic_migrate(text,jsonb,text,text,jsonb) FROM PUBLIC;
