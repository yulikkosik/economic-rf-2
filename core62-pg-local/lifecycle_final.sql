DO $$ BEGIN
IF NOT EXISTS (SELECT FROM core62_authority_candidate.plan_state WHERE plan_id='a' AND dispatch_state='blocked' AND NOT reservation_active AND closure_reason='accepted_result' AND result->>'result_ref'='run-a' AND jsonb_array_length(conflict_evidence)=1) THEN RAISE EXCEPTION 'late conflict state not durable'; END IF;
IF NOT EXISTS (SELECT FROM core62_authority_candidate.dispatch_run_claims WHERE run_ref='run-a-late' AND plan_id='a') THEN RAISE EXCEPTION 'late conflict claim lost'; END IF;
IF NOT EXISTS (SELECT FROM core62_authority_candidate.plan_state WHERE plan_id='e' AND dispatch_state='blocked' AND NOT reservation_active AND closure_reason='verified_no_run' AND result IS NULL AND jsonb_array_length(conflict_evidence)=1) THEN RAISE EXCEPTION 'late no-run conflict lost'; END IF;
END $$;
SET SESSION AUTHORIZATION fixture_reconciler;
DO $$ BEGIN
BEGIN PERFORM core62_authority_candidate.finish('a'); RAISE EXCEPTION 'late accepted replay after restart'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
BEGIN PERFORM core62_authority_candidate.finish_no_run('e','intent-e','cancel-e'); RAISE EXCEPTION 'late no-run replay after restart'; EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
IF core62_authority_candidate.finish('d')<>'finished' THEN RAISE EXCEPTION 'uncontested other plan cannot finish'; END IF;
END $$;
SET SESSION AUTHORIZATION postgres;
