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
