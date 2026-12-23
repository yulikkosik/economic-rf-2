-- Isolated candidate, disposable PostgreSQL only. No production migration/grants.
BEGIN;
CREATE SCHEMA core62_authority_candidate;
REVOKE ALL ON SCHEMA core62_authority_candidate FROM PUBLIC;

-- Trusted administrator seeds one row from an independently frozen reservation.
-- Every subsequent operation takes the SAME plan row lock. No detached V7 mirror.
CREATE TABLE core62_authority_candidate.plan_state (
 plan_id text PRIMARY KEY CHECK (btrim(plan_id)<>''),
 reservation_owner text NOT NULL CHECK (btrim(reservation_owner)<>''),
 reservation_active boolean NOT NULL DEFAULT true,
 reservation_document jsonb NOT NULL CHECK (jsonb_typeof(reservation_document)='object'
   AND reservation_document ?& ARRAY['id','owner','scope','tasks','status','started_at']
   AND reservation_document->>'id' IS NOT NULL AND reservation_document->>'id'=plan_id
   AND reservation_document->>'owner' IS NOT NULL AND reservation_document->>'owner'=reservation_owner),
 intent_id text NOT NULL UNIQUE CHECK (btrim(intent_id)<>''),
 dispatch_state text NOT NULL CHECK (dispatch_state IN ('prepared','ambiguous','dispatched','blocked','reconciled_not_found','cancelled')),
 run_ref text,
 dispatch_proof jsonb,
 no_run_proof jsonb,
 cancellation_proof_ref text,
 closed_at timestamptz,
 closure_reason text CHECK (closure_reason IN ('accepted_result','verified_no_run')),
 conflict_evidence jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(conflict_evidence)='array'),
 worker_role name NOT NULL,
 reviewer_role name NOT NULL,
 reconciler_role name NOT NULL,
 worker_id text NOT NULL CHECK (btrim(worker_id)<>''),
 author_label text NOT NULL CHECK (btrim(author_label)<>''),
 author_identity text NOT NULL CHECK (btrim(author_identity)<>''),
 reviewer_label text NOT NULL CHECK (btrim(reviewer_label)<>''),
 reviewer_identity text NOT NULL CHECK (btrim(reviewer_identity)<>''),
 fence bigint NOT NULL DEFAULT 0 CHECK (fence>=0),
 expires_at timestamptz,
 result jsonb,
 admitted_at timestamptz,
 CHECK (worker_role<>reviewer_role AND worker_role<>reconciler_role AND reviewer_role<>reconciler_role),
 CHECK (author_label<>reviewer_label AND author_identity<>reviewer_identity),
 CHECK (dispatch_state<>'dispatched' OR (run_ref IS NOT NULL AND btrim(run_ref)<>''
                                       AND conflict_evidence='[]'::jsonb AND dispatch_proof IS NOT NULL
                                       AND jsonb_typeof(dispatch_proof)='object'
                                       AND dispatch_proof ?& ARRAY['run_ref','intent_id','proof_ref','observed_at']
                                       AND dispatch_proof->>'run_ref' IS NOT NULL
                                       AND dispatch_proof->>'intent_id' IS NOT NULL
                                       AND dispatch_proof->>'proof_ref' IS NOT NULL
                                       AND btrim(dispatch_proof->>'proof_ref')<>''
                                       AND dispatch_proof->>'observed_at' IS NOT NULL
                                       AND dispatch_proof->>'run_ref'=run_ref AND dispatch_proof->>'intent_id'=intent_id)),
 CHECK (reservation_active=(closed_at IS NULL)),
 CHECK ((closed_at IS NULL)=(closure_reason IS NULL)),
 CHECK (dispatch_state NOT IN ('reconciled_not_found','cancelled') OR
       (run_ref IS NULL AND no_run_proof IS NOT NULL AND
        no_run_proof->>'kind' IS NOT NULL AND no_run_proof->>'kind'='authoritative_no_run'
        AND no_run_proof->>'proof_ref' IS NOT NULL AND btrim(no_run_proof->>'proof_ref')<>''
        AND no_run_proof->>'observed_at' IS NOT NULL)),
 CHECK (dispatch_state<>'cancelled' OR (cancellation_proof_ref IS NOT NULL AND btrim(cancellation_proof_ref)<>'')),
 CHECK ((result IS NULL)=(admitted_at IS NULL)),
 CHECK (result IS NULL OR (jsonb_typeof(result)='object' AND
       result ?& ARRAY['result_ref','author','reviewer','fence','worker_id','author_identity','reviewer_identity',
                        'content_sha256','review_evidence_ref','review_evidence_sha256','intent_id'])),
 CHECK (admitted_at IS NULL OR (expires_at IS NOT NULL AND admitted_at<expires_at))
);
CREATE UNIQUE INDEX one_active_owner ON core62_authority_candidate.plan_state(reservation_owner)
 WHERE reservation_active;
-- A verified cancellation receipt is immutable evidence for exactly one intent.
CREATE UNIQUE INDEX one_cancellation_receipt ON core62_authority_candidate.plan_state(cancellation_proof_ref)
 WHERE cancellation_proof_ref IS NOT NULL;
-- Exact prior fence is imported by trusted migration; never reset on acquire.
CREATE TABLE core62_authority_candidate.reviews (
 plan_id text PRIMARY KEY REFERENCES core62_authority_candidate.plan_state(plan_id),
 fence bigint NOT NULL CHECK (fence>0),
 intent_id text NOT NULL,
 run_ref text NOT NULL,
 reviewer_role name NOT NULL,
 content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$' AND content_sha256<>repeat('0',64)),
 review_evidence_ref text NOT NULL UNIQUE CHECK (btrim(review_evidence_ref)<>'' AND review_evidence_ref !~ '^[[:space:]]|[[:space:]]$'),
 review_evidence_sha256 text NOT NULL UNIQUE CHECK (review_evidence_sha256 ~ '^[0-9a-f]{64}$' AND review_evidence_sha256<>repeat('0',64)),
 reviewed_at timestamptz NOT NULL
);
-- Fresh fixture receipt authority; production import must pin and populate every
-- prior positive observation/run/proof before any role receives EXECUTE.
CREATE TABLE core62_authority_candidate.dispatch_run_claims (
 run_ref text PRIMARY KEY CHECK (btrim(run_ref)<>''),
 plan_id text NOT NULL REFERENCES core62_authority_candidate.plan_state(plan_id),
 intent_id text NOT NULL CHECK (btrim(intent_id)<>'')
);
CREATE TABLE core62_authority_candidate.dispatch_proof_claims (
 proof_ref text PRIMARY KEY CHECK (btrim(proof_ref)<>''),
 plan_id text NOT NULL REFERENCES core62_authority_candidate.plan_state(plan_id),
 intent_id text NOT NULL CHECK (btrim(intent_id)<>''),
 run_ref text NOT NULL CHECK (btrim(run_ref)<>'')
);
REVOKE ALL ON ALL TABLES IN SCHEMA core62_authority_candidate FROM PUBLIC;

-- Reconcile with an independently authenticated principal, only exact positive
-- receipt accepted; contradictory or uncertain observations HOLD conservatively.
-- Audit evidence is preserved even if plan already closed, but cannot reactivate.
CREATE FUNCTION core62_authority_candidate.reconcile(
 p_plan text,p_intent text,p_observation text,p_run text,p_proof_ref text,p_authoritative_no_run boolean DEFAULT false
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE w core62_authority_candidate.plan_state%ROWTYPE; target text; collision boolean:=false;
 r_claim core62_authority_candidate.dispatch_run_claims%ROWTYPE;
 p_claim core62_authority_candidate.dispatch_proof_claims%ROWTYPE;
BEGIN
 IF p_intent IS NULL OR p_observation IS NULL OR p_observation NOT IN ('found','not_found','unknown')
   OR p_proof_ref IS NULL OR btrim(p_proof_ref)=''
   OR (p_observation='found' AND (p_run IS NULL OR btrim(p_run)=''))
   OR (p_observation<>'found' AND p_run IS NOT NULL)
   OR (p_observation='not_found' AND p_authoritative_no_run IS DISTINCT FROM true) THEN
  RAISE EXCEPTION 'invalid receipt' USING ERRCODE='22023';
 END IF;
 SELECT * INTO w FROM core62_authority_candidate.plan_state
  WHERE plan_id=p_plan AND intent_id=p_intent AND reconciler_role=session_user FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'unauthorized or mismatched intent' USING ERRCODE='42501'; END IF;
 -- Every positive observation reserves its run/proof even when not admissible.
 -- Existing independent plans stay untouched; conflicting incoming plan is held.
 IF p_observation='found' THEN
   INSERT INTO core62_authority_candidate.dispatch_run_claims VALUES(p_run,p_plan,p_intent)
     ON CONFLICT(run_ref) DO NOTHING;
   SELECT * INTO STRICT r_claim FROM core62_authority_candidate.dispatch_run_claims WHERE run_ref=p_run;
   INSERT INTO core62_authority_candidate.dispatch_proof_claims VALUES(p_proof_ref,p_plan,p_intent,p_run)
     ON CONFLICT(proof_ref) DO NOTHING;
   SELECT * INTO STRICT p_claim FROM core62_authority_candidate.dispatch_proof_claims WHERE proof_ref=p_proof_ref;
   collision := (r_claim.plan_id,r_claim.intent_id) IS DISTINCT FROM (p_plan,p_intent)
                OR (p_claim.plan_id,p_claim.intent_id,p_claim.run_ref) IS DISTINCT FROM (p_plan,p_intent,p_run);
 END IF;
 -- Positive conflict is sticky, including late positive receipts after release.
 IF collision THEN target:='blocked';
 ELSIF w.dispatch_state='blocked' THEN
   IF p_observation<>'found' THEN RETURN 'blocked'; END IF;
   target:='blocked';
 ELSIF w.dispatch_state='dispatched' THEN
   IF p_observation='found' AND w.run_ref=p_run THEN RETURN 'dispatched'; END IF;
   IF p_observation='unknown' THEN RAISE EXCEPTION 'confirmed dispatch' USING ERRCODE='55000'; END IF;
   target:='blocked';
 ELSIF w.dispatch_state='reconciled_not_found' THEN
   IF p_observation='not_found' THEN RETURN 'reconciled_not_found'; END IF;
   IF p_observation='unknown' THEN RAISE EXCEPTION 'confirmed no-run' USING ERRCODE='55000'; END IF;
   target:='blocked';
 ELSIF w.dispatch_state='cancelled' THEN
   IF p_observation<>'found' THEN RAISE EXCEPTION 'terminal cancellation' USING ERRCODE='55000'; END IF;
   target:='blocked';
 ELSIF NOT w.reservation_active THEN target:='blocked';
 ELSIF p_observation='found' AND w.run_ref IS NULL AND w.conflict_evidence='[]'::jsonb THEN target:='dispatched';
 ELSIF p_observation='unknown' THEN target:='ambiguous';
 ELSIF p_observation='not_found' AND w.dispatch_state='prepared' THEN target:='reconciled_not_found';
 ELSE target:='blocked';
 END IF;
 UPDATE core62_authority_candidate.plan_state
 SET dispatch_state=target,
     run_ref=CASE WHEN target='dispatched' THEN p_run ELSE w.run_ref END,
     dispatch_proof=CASE WHEN target='dispatched' THEN jsonb_build_object('run_ref',p_run,'intent_id',p_intent,'proof_ref',p_proof_ref,'observed_at',clock_timestamp()) ELSE w.dispatch_proof END,
     no_run_proof=CASE WHEN p_observation='not_found' THEN jsonb_build_object('kind','authoritative_no_run','proof_ref',p_proof_ref,'observed_at',clock_timestamp()) ELSE w.no_run_proof END,
     conflict_evidence=CASE WHEN target='blocked' AND NOT EXISTS(
         SELECT 1 FROM jsonb_array_elements(w.conflict_evidence) e
         WHERE e->>'observation'=p_observation AND (e->>'run_ref') IS NOT DISTINCT FROM p_run
           AND e->>'proof_ref'=p_proof_ref) THEN
         w.conflict_evidence||jsonb_build_array(jsonb_build_object('observation',p_observation,'run_ref',p_run,
             'proof_ref',p_proof_ref,'observed_at',clock_timestamp()))
         ELSE w.conflict_evidence END
 WHERE plan_id=p_plan;
 RETURN target;
END $$;

-- Only a reconciler role may assert externally verified absence plus no-live-dispatch.
-- No assertion here independently proves those claims; external verifier required.
CREATE FUNCTION core62_authority_candidate.cancel_intent(
 p_plan text,p_intent text,p_proof_ref text,p_authoritative_no_run boolean,p_no_live_dispatch boolean
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE w core62_authority_candidate.plan_state%ROWTYPE;
BEGIN
 IF p_proof_ref IS NULL OR btrim(p_proof_ref)='' OR p_authoritative_no_run IS DISTINCT FROM true OR p_no_live_dispatch IS DISTINCT FROM true THEN
  RAISE EXCEPTION 'unverified cancellation' USING ERRCODE='22023';
 END IF;
 SELECT * INTO w FROM core62_authority_candidate.plan_state
 WHERE plan_id=p_plan AND intent_id=p_intent AND reconciler_role=session_user FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'unauthorized reconciler' USING ERRCODE='42501'; END IF;
 IF w.dispatch_state='cancelled' AND w.cancellation_proof_ref=p_proof_ref THEN RETURN 'duplicate'; END IF;
 IF NOT w.reservation_active OR w.dispatch_state NOT IN ('prepared','ambiguous','reconciled_not_found')
   OR w.run_ref IS NOT NULL OR w.conflict_evidence<>'[]'::jsonb OR w.result IS NOT NULL THEN
  RAISE EXCEPTION 'cannot cancel held intent' USING ERRCODE='55000';
 END IF;
 UPDATE core62_authority_candidate.plan_state SET dispatch_state='cancelled',
  cancellation_proof_ref=p_proof_ref,
  no_run_proof=coalesce(w.no_run_proof,jsonb_build_object('kind','authoritative_no_run','proof_ref',p_proof_ref,'observed_at',clock_timestamp()))
 WHERE plan_id=p_plan;
 RETURN 'cancelled';
END $$;

CREATE FUNCTION core62_authority_candidate.acquire(p_plan text,p_ttl integer)
 RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE w core62_authority_candidate.plan_state%ROWTYPE; t timestamptz; f bigint;
BEGIN
 IF p_ttl IS NULL OR p_ttl NOT BETWEEN 1 AND 600 THEN RAISE EXCEPTION 'bad ttl' USING ERRCODE='22023'; END IF;
 SELECT * INTO w FROM core62_authority_candidate.plan_state
 WHERE plan_id=p_plan AND worker_role=session_user FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'unauthorized worker' USING ERRCODE='42501'; END IF;
 t:=clock_timestamp();
 IF NOT w.reservation_active OR w.dispatch_state<>'dispatched' OR w.conflict_evidence<>'[]'::jsonb
    OR NOT EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_run_claims q
    JOIN core62_authority_candidate.dispatch_proof_claims p ON p.plan_id=q.plan_id AND p.intent_id=q.intent_id AND p.run_ref=q.run_ref
    WHERE q.plan_id=w.plan_id AND q.intent_id=w.intent_id AND q.run_ref=w.run_ref AND p.proof_ref=w.dispatch_proof->>'proof_ref')
    OR w.result IS NOT NULL OR w.expires_at>t OR w.fence=9223372036854775807
    OR EXISTS(SELECT 1 FROM core62_authority_candidate.reviews WHERE plan_id=p_plan) THEN
  RAISE EXCEPTION 'plan held or lease unavailable' USING ERRCODE='55000';
 END IF;
 UPDATE core62_authority_candidate.plan_state SET fence=w.fence+1,expires_at=t+make_interval(secs=>p_ttl)
 WHERE plan_id=p_plan RETURNING fence INTO f;
 RETURN f;
END $$;

CREATE FUNCTION core62_authority_candidate.heartbeat(p_plan text,p_fence bigint,p_ttl integer)
 RETURNS timestamptz LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE t timestamptz;
BEGIN
 IF p_fence IS NULL OR p_fence<1 OR p_ttl IS NULL OR p_ttl NOT BETWEEN 1 AND 600 THEN RAISE EXCEPTION 'bad heartbeat' USING ERRCODE='22023'; END IF;
 PERFORM 1 FROM core62_authority_candidate.plan_state WHERE plan_id=p_plan AND worker_role=session_user FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'unauthorized worker' USING ERRCODE='42501'; END IF;
 UPDATE core62_authority_candidate.plan_state SET expires_at=greatest(expires_at,clock_timestamp()+make_interval(secs=>p_ttl))
 WHERE plan_id=p_plan AND fence=p_fence AND reservation_active AND dispatch_state='dispatched'
 AND conflict_evidence='[]'::jsonb AND result IS NULL AND expires_at>clock_timestamp()
 AND EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_run_claims q
    JOIN core62_authority_candidate.dispatch_proof_claims p ON p.plan_id=q.plan_id AND p.intent_id=q.intent_id AND p.run_ref=q.run_ref
    WHERE q.plan_id=plan_state.plan_id AND q.intent_id=plan_state.intent_id AND q.run_ref=plan_state.run_ref AND p.proof_ref=plan_state.dispatch_proof->>'proof_ref')
 RETURNING expires_at INTO t;
 IF NOT FOUND THEN RAISE EXCEPTION 'stale lease' USING ERRCODE='55000'; END IF;
 RETURN t;
END $$;

-- Reviewer records approval of exact artifact bytes and exact evidence bytes,
-- independently authenticated DB role (NOT a claim from worker).
CREATE FUNCTION core62_authority_candidate.record_review(p_plan text,p_intent text,p_run text,p_fence bigint,
 p_artifact bytea,p_review_evidence bytea,p_review_ref text)
 RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE w core62_authority_candidate.plan_state%ROWTYPE;
BEGIN
 IF p_intent IS NULL OR p_run IS NULL OR p_fence IS NULL OR p_fence<1
    OR p_artifact IS NULL OR p_review_evidence IS NULL OR p_review_ref IS NULL OR btrim(p_review_ref)='' OR p_review_ref ~ '^[[:space:]]|[[:space:]]$'
    OR octet_length(p_artifact) NOT BETWEEN 1 AND 10485760 OR octet_length(p_review_evidence) NOT BETWEEN 1 AND 1048576 THEN
   RAISE EXCEPTION 'invalid review' USING ERRCODE='22023';
 END IF;
 SELECT * INTO w FROM core62_authority_candidate.plan_state
 WHERE plan_id=p_plan AND reviewer_role=session_user AND reviewer_role<>worker_role FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'unauthorized reviewer' USING ERRCODE='42501'; END IF;
 IF NOT w.reservation_active OR w.dispatch_state<>'dispatched' OR w.conflict_evidence<>'[]'::jsonb OR w.result IS NOT NULL
    OR NOT EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_run_claims q
    JOIN core62_authority_candidate.dispatch_proof_claims p ON p.plan_id=q.plan_id AND p.intent_id=q.intent_id AND p.run_ref=q.run_ref
    WHERE q.plan_id=w.plan_id AND q.intent_id=w.intent_id AND q.run_ref=w.run_ref AND p.proof_ref=w.dispatch_proof->>'proof_ref')
    OR w.intent_id<>p_intent OR w.run_ref<>p_run OR w.fence<>p_fence OR w.expires_at IS NULL OR w.expires_at<=clock_timestamp() THEN
   RAISE EXCEPTION 'stale review' USING ERRCODE='55000';
 END IF;
 INSERT INTO core62_authority_candidate.reviews VALUES
 (p_plan,p_fence,p_intent,p_run,session_user,encode(sha256(p_artifact),'hex'),p_review_ref,
   encode(sha256(p_review_evidence),'hex'),clock_timestamp());
END $$;

-- Complete 11-field result constructed exclusively from trusted authority and
-- independent recorded review; final server-time check occurs on write.
CREATE FUNCTION core62_authority_candidate.accept_result(p_plan text,p_intent text,p_run text,p_fence bigint,
 p_artifact bytea,p_review_evidence bytea,p_review_ref text)
 RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE w core62_authority_candidate.plan_state%ROWTYPE; r core62_authority_candidate.reviews%ROWTYPE; result_json jsonb;
BEGIN
 IF p_intent IS NULL OR p_run IS NULL OR p_fence IS NULL OR p_fence<1
    OR p_artifact IS NULL OR p_review_evidence IS NULL OR p_review_ref IS NULL OR btrim(p_review_ref)='' OR p_review_ref ~ '^[[:space:]]|[[:space:]]$'
    OR octet_length(p_artifact) NOT BETWEEN 1 AND 10485760 OR octet_length(p_review_evidence) NOT BETWEEN 1 AND 1048576 THEN
   RAISE EXCEPTION 'invalid result' USING ERRCODE='22023';
 END IF;
 SELECT * INTO w FROM core62_authority_candidate.plan_state
 WHERE plan_id=p_plan AND worker_role=session_user FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'unauthorized worker' USING ERRCODE='42501'; END IF;
 SELECT * INTO r FROM core62_authority_candidate.reviews
 WHERE plan_id=p_plan AND fence=p_fence AND intent_id=p_intent AND run_ref=p_run
 AND reviewer_role=w.reviewer_role AND reviewer_role<>w.worker_role
 AND content_sha256=encode(sha256(p_artifact),'hex') AND review_evidence_ref=p_review_ref
 AND review_evidence_sha256=encode(sha256(p_review_evidence),'hex');
 IF NOT FOUND THEN RAISE EXCEPTION 'unreviewed or mismatched result' USING ERRCODE='55000'; END IF;
 result_json:=jsonb_build_object('result_ref',p_run,'author',w.author_label,'reviewer',w.reviewer_label,
   'fence',p_fence,'worker_id',w.worker_id,'author_identity',w.author_identity,'reviewer_identity',w.reviewer_identity,
   'content_sha256',r.content_sha256,'review_evidence_ref',r.review_evidence_ref,
   'review_evidence_sha256',r.review_evidence_sha256,'intent_id',p_intent);
 UPDATE core62_authority_candidate.plan_state SET result=result_json,admitted_at=clock_timestamp()
 WHERE plan_id=p_plan AND reservation_active AND dispatch_state='dispatched' AND conflict_evidence='[]'::jsonb
   AND intent_id=p_intent AND run_ref=p_run AND fence=p_fence AND worker_role=session_user
   AND result IS NULL AND expires_at>clock_timestamp()
   AND EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_run_claims q
    JOIN core62_authority_candidate.dispatch_proof_claims p ON p.plan_id=q.plan_id AND p.intent_id=q.intent_id AND p.run_ref=q.run_ref
    WHERE q.plan_id=plan_state.plan_id AND q.intent_id=plan_state.intent_id AND q.run_ref=plan_state.run_ref AND p.proof_ref=plan_state.dispatch_proof->>'proof_ref');
 IF NOT FOUND THEN RAISE EXCEPTION 'plan held or stale result' USING ERRCODE='55000'; END IF;
 RETURN result_json;
END $$;

-- Only reconciler can close accepted reservation; conflict blocks finish.
CREATE FUNCTION core62_authority_candidate.finish(p_plan text) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE w core62_authority_candidate.plan_state%ROWTYPE;
BEGIN
 SELECT * INTO w FROM core62_authority_candidate.plan_state WHERE plan_id=p_plan AND reconciler_role=session_user FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'unauthorized reconciler' USING ERRCODE='42501'; END IF;
 IF NOT w.reservation_active AND w.closure_reason='accepted_result'
  AND w.dispatch_state='dispatched' AND w.conflict_evidence='[]'::jsonb AND w.result IS NOT NULL
  AND EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_run_claims q
    JOIN core62_authority_candidate.dispatch_proof_claims p ON p.plan_id=q.plan_id AND p.intent_id=q.intent_id AND p.run_ref=q.run_ref
    WHERE q.plan_id=w.plan_id AND q.intent_id=w.intent_id AND q.run_ref=w.run_ref AND p.proof_ref=w.dispatch_proof->>'proof_ref') THEN RETURN 'duplicate'; END IF;
 UPDATE core62_authority_candidate.plan_state SET reservation_active=false,
  closure_reason='accepted_result',closed_at=clock_timestamp()
 WHERE plan_id=p_plan AND reservation_active AND dispatch_state='dispatched'
  AND conflict_evidence='[]'::jsonb AND result IS NOT NULL
   AND EXISTS(SELECT 1 FROM core62_authority_candidate.dispatch_run_claims q
    JOIN core62_authority_candidate.dispatch_proof_claims p ON p.plan_id=q.plan_id AND p.intent_id=q.intent_id AND p.run_ref=q.run_ref
    WHERE q.plan_id=plan_state.plan_id AND q.intent_id=plan_state.intent_id AND q.run_ref=plan_state.run_ref AND p.proof_ref=plan_state.dispatch_proof->>'proof_ref')
  AND (expires_at IS NULL OR expires_at<=clock_timestamp());
 IF NOT FOUND THEN RAISE EXCEPTION 'cannot close held or leased plan' USING ERRCODE='55000'; END IF;
 RETURN 'finished';
END $$;

CREATE FUNCTION core62_authority_candidate.finish_no_run(p_plan text,p_intent text,p_proof_ref text) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE w core62_authority_candidate.plan_state%ROWTYPE;
BEGIN
 SELECT * INTO w FROM core62_authority_candidate.plan_state
 WHERE plan_id=p_plan AND intent_id=p_intent AND reconciler_role=session_user FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'unauthorized reconciler' USING ERRCODE='42501'; END IF;
 IF NOT w.reservation_active AND w.closure_reason='verified_no_run' AND w.cancellation_proof_ref=p_proof_ref
  AND w.dispatch_state='cancelled' AND w.conflict_evidence='[]'::jsonb AND w.result IS NULL AND w.run_ref IS NULL
  AND w.no_run_proof->>'kind'='authoritative_no_run' THEN RETURN 'duplicate'; END IF;
 UPDATE core62_authority_candidate.plan_state SET reservation_active=false,
  closure_reason='verified_no_run',closed_at=clock_timestamp()
 WHERE plan_id=p_plan AND reservation_active AND dispatch_state='cancelled'
  AND cancellation_proof_ref=p_proof_ref AND no_run_proof->>'kind'='authoritative_no_run'
  AND conflict_evidence='[]'::jsonb AND result IS NULL AND run_ref IS NULL
  AND (expires_at IS NULL OR expires_at<=clock_timestamp());
 IF NOT FOUND THEN RAISE EXCEPTION 'cannot close unverified, held or leased plan' USING ERRCODE='55000'; END IF;
 RETURN 'finished_no_run';
END $$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA core62_authority_candidate FROM PUBLIC;
COMMIT;
