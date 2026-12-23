DO $$ DECLARE r jsonb; BEGIN
SELECT result INTO r FROM core62_authority_candidate.plan_state WHERE plan_id='a';
IF r<>jsonb_build_object('result_ref','run-a','author','writer','reviewer','reviewer','fence',1,'worker_id','worker','author_identity','identity_w','reviewer_identity','identity_r','content_sha256',encode(sha256('artifact'::bytea),'hex'),'review_evidence_ref','review-a','review_evidence_sha256',encode(sha256('receipt-a'::bytea),'hex'),'intent_id','intent-a') THEN RAISE EXCEPTION 'persisted result mismatch'; END IF;
IF (SELECT count(*) FROM core62_authority_candidate.reviews)<>2 OR (SELECT count(*) FROM core62_authority_candidate.dispatch_run_claims)<>4 OR (SELECT count(*) FROM core62_authority_candidate.dispatch_proof_claims)<>5 THEN RAISE EXCEPTION 'persisted registry cardinalities'; END IF;
IF NOT EXISTS (SELECT FROM core62_authority_candidate.dispatch_run_claims WHERE run_ref='run-e' AND plan_id='e' AND intent_id='intent-e') THEN RAISE EXCEPTION 'late observed claim lost'; END IF;
IF NOT EXISTS (SELECT FROM core62_authority_candidate.dispatch_proof_claims WHERE proof_ref='proof-b' AND plan_id='b' AND intent_id='intent-b' AND run_ref='run-a') THEN RAISE EXCEPTION 'conflicting proof lost'; END IF;
END $$;
SET SESSION AUTHORIZATION fixture_writer;
DO $$ BEGIN
BEGIN PERFORM core62_authority_candidate.accept_result('a','intent-a','run-a',1,'artifact','receipt-a','review-a'); RAISE EXCEPTION 'committed result replay'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
BEGIN PERFORM core62_authority_candidate.acquire('e',20); RAISE EXCEPTION 'late cancelled plan acquired'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
END $$;
SET SESSION AUTHORIZATION postgres;
SET SESSION AUTHORIZATION fixture_reconciler;
DO $$ BEGIN
IF core62_authority_candidate.finish('a')<>'finished' OR core62_authority_candidate.finish('a')<>'duplicate' THEN RAISE EXCEPTION 'finish/duplicate'; END IF;
IF core62_authority_candidate.reconcile('a','intent-a','found','run-a-late','proof-a-late')<>'blocked' THEN RAISE EXCEPTION 'late result conflict not recorded'; END IF;
BEGIN PERFORM core62_authority_candidate.finish('a'); RAISE EXCEPTION 'DEFECT_FINISH_LATE_CONFLICT_DUPLICATE'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
END $$;
SET SESSION AUTHORIZATION postgres;
