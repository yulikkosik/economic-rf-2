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
