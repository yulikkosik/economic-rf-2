INSERT INTO core62_authority_candidate.plan_state(plan_id,reservation_owner,reservation_document,intent_id,dispatch_state,worker_role,reviewer_role,reconciler_role,worker_id,author_label,author_identity,reviewer_label,reviewer_identity)
SELECT id,'owner-'||id,jsonb_build_object('id',id,'owner','owner-'||id,'scope','fixture','tasks',jsonb_build_array('test'),'status','active','started_at','fixture'),'intent-'||id,'prepared','fixture_writer','fixture_reviewer','fixture_reconciler','worker','writer','identity_w','reviewer','identity_r'
FROM unnest(ARRAY['a','b','c','d','e','f','g']) AS id;
SET SESSION AUTHORIZATION fixture_reconciler;
DO $$ BEGIN
IF core62_authority_candidate.reconcile('a','intent-a','found','run-a','proof-a')<>'dispatched' THEN RAISE EXCEPTION 'a dispatch'; END IF;
IF core62_authority_candidate.reconcile('a','intent-a','found','run-a','proof-a')<>'dispatched' THEN RAISE EXCEPTION 'a duplicate'; END IF;
IF core62_authority_candidate.reconcile('b','intent-b','found','run-a','proof-b')<>'blocked' THEN RAISE EXCEPTION 'cross-plan run'; END IF;
IF core62_authority_candidate.reconcile('c','intent-c','found','run-c','proof-a')<>'blocked' THEN RAISE EXCEPTION 'cross-plan proof'; END IF;
IF core62_authority_candidate.reconcile('d','intent-d','found','run-d','proof-d')<>'dispatched' THEN RAISE EXCEPTION 'd dispatch'; END IF;
IF core62_authority_candidate.cancel_intent('e','intent-e','cancel-e',true,true)<>'cancelled' THEN RAISE EXCEPTION 'e cancel'; END IF;
IF core62_authority_candidate.finish_no_run('e','intent-e','cancel-e')<>'finished_no_run' THEN RAISE EXCEPTION 'e finish'; END IF;
BEGIN PERFORM core62_authority_candidate.cancel_intent('f','intent-f','cancel-e',true,true); RAISE EXCEPTION 'cancel proof reused'; EXCEPTION WHEN unique_violation THEN NULL; END;
IF core62_authority_candidate.reconcile('e','intent-e','found','run-e','proof-e')<>'blocked' THEN RAISE EXCEPTION 'late positive'; END IF;
BEGIN PERFORM core62_authority_candidate.finish_no_run('e','intent-e','cancel-e'); RAISE EXCEPTION 'late no-run duplicate'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
IF core62_authority_candidate.reconcile('g','intent-g','found','run-e','proof-g')<>'blocked' THEN RAISE EXCEPTION 'late observed run reused'; END IF;
END $$;
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_writer;
DO $$ DECLARE t timestamptz; BEGIN
IF core62_authority_candidate.acquire('a',20)<>1 OR core62_authority_candidate.acquire('d',20)<>1 THEN RAISE EXCEPTION 'acquire failed'; END IF;
t:=core62_authority_candidate.heartbeat('a',1,1);
IF t<clock_timestamp()+interval '10 seconds' THEN RAISE EXCEPTION 'heartbeat shrank'; END IF;
BEGIN PERFORM core62_authority_candidate.acquire('b',20); RAISE EXCEPTION 'blocked plan acquired'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
BEGIN PERFORM core62_authority_candidate.heartbeat('a',2,20); RAISE EXCEPTION 'stale fence renewed'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
END $$;
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_reviewer;
DO $$ BEGIN
PERFORM core62_authority_candidate.record_review('a','intent-a','run-a',1,'artifact','receipt-a','review-a');
BEGIN PERFORM core62_authority_candidate.record_review('d','intent-d','run-d',1,'artifact','receipt-d','review-a'); RAISE EXCEPTION 'review ref reuse'; EXCEPTION WHEN unique_violation THEN NULL; END;
BEGIN PERFORM core62_authority_candidate.record_review('d','intent-d','run-d',1,'artifact','receipt-d',' review-a'); RAISE EXCEPTION 'review whitespace'; EXCEPTION WHEN invalid_parameter_value THEN NULL; END;
PERFORM core62_authority_candidate.record_review('d','intent-d','run-d',1,'artifact','receipt-d','review-d');
END $$;
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_writer;
DO $$ DECLARE r jsonb; BEGIN
BEGIN PERFORM core62_authority_candidate.accept_result('a','intent-a','run-a',1,'artifact','receipt-d','review-d'); RAISE EXCEPTION 'cross-plan review accepted'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
r:=core62_authority_candidate.accept_result('a','intent-a','run-a',1,'artifact','receipt-a','review-a');
IF r<>jsonb_build_object('result_ref','run-a','author','writer','reviewer','reviewer','fence',1,'worker_id','worker','author_identity','identity_w','reviewer_identity','identity_r','content_sha256',encode(sha256('artifact'::bytea),'hex'),'review_evidence_ref','review-a','review_evidence_sha256',encode(sha256('receipt-a'::bytea),'hex'),'intent_id','intent-a') THEN RAISE EXCEPTION '11-field result mismatch'; END IF;
PERFORM core62_authority_candidate.accept_result('d','intent-d','run-d',1,'artifact','receipt-d','review-d');
END $$;
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_reconciler;
DO $$ BEGIN
BEGIN PERFORM core62_authority_candidate.finish('a'); RAISE EXCEPTION 'live lease closed'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
END $$;
SET SESSION AUTHORIZATION postgres;
-- Advance fixture expiry while preserving admitted-at constraints (admin only).
UPDATE core62_authority_candidate.plan_state SET expires_at=admitted_at+interval '1 millisecond' WHERE plan_id IN ('a','d');
SELECT pg_sleep(0.02);
