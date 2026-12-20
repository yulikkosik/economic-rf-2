-- Review-only fixture. Run only in an explicitly approved disposable PostgreSQL DB.
-- No LOGIN roles, sender, network, jobs, triggers or automatic retry.
-- Trusted upstream must establish scheduler identity, approval/digest and normal quota.
-- Results are fixture classifications only: sent=false, runtime_verified=false.
BEGIN;

CREATE ROLE dwf_claim_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE dwf_receipt_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA dwf;
REVOKE ALL ON SCHEMA dwf FROM PUBLIC;
GRANT USAGE ON SCHEMA dwf TO dwf_claim_api, dwf_receipt_api;

CREATE TABLE dwf.claims (
    recipient text NOT NULL CHECK (recipient = 'dot'),
    task_id text NOT NULL CHECK (length(task_id) BETWEEN 5 AND 64
        AND task_id !~ '[^A-Z0-9-]' AND task_id ~ '^DOT-[A-Z0-9]{1,16}(-[A-Z0-9]{1,16}){0,4}$'),
    generation integer NOT NULL CHECK (generation BETWEEN 1 AND 999999),
    revision text NOT NULL CHECK (length(revision) = 40 AND revision ~ '^[a-f0-9]{40}$'
        AND revision <> repeat('0', 40)),
    approval_digest text NOT NULL CHECK (length(approval_digest) = 64
        AND approval_digest ~ '^[a-f0-9]{64}$' AND approval_digest <> repeat('0', 64)),
    occurrence_id text NOT NULL CHECK (length(occurrence_id) BETWEEN 1 AND 96
        AND occurrence_id !~ '[^A-Za-z0-9_-]'),
    claim_id uuid NOT NULL UNIQUE,
    state text NOT NULL CHECK (state IN ('claimed', 'outcome_unknown', 'reconciled')),
    receipt_id text UNIQUE CHECK (length(receipt_id) BETWEEN 6 AND 69
        AND left(receipt_id, 5) = 'MOCK-' AND receipt_id !~ '[^A-Za-z0-9_-]'),
    PRIMARY KEY (recipient, task_id, generation),
    CHECK ((state = 'reconciled') = (receipt_id IS NOT NULL))
);
REVOKE ALL ON TABLE dwf.claims FROM PUBLIC, dwf_claim_api, dwf_receipt_api;

CREATE FUNCTION dwf.try_claim(p_recipient text, p_task text, p_generation integer,
    p_revision text, p_digest text, p_occurrence text, p_claim uuid) RETURNS text
LANGUAGE plpgsql VOLATILE STRICT SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    observed dwf.claims%ROWTYPE;
BEGIN
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RETURN 'hold_unsupported_isolation';
    END IF;
    INSERT INTO dwf.claims VALUES
        (p_recipient, p_task, p_generation, p_revision, p_digest, p_occurrence, p_claim, 'claimed', NULL)
    ON CONFLICT (recipient, task_id, generation) DO NOTHING;
    IF FOUND THEN
        RETURN 'claimed_fixture_only';
    END IF;
    -- Separate READ COMMITTED statement: observe the committed winner after conflict.
    SELECT * INTO observed FROM dwf.claims
      WHERE recipient = p_recipient AND task_id = p_task AND generation = p_generation;
    IF NOT FOUND THEN
        RETURN 'hold_unknown';
    END IF;
    IF (observed.revision, observed.approval_digest) IS DISTINCT FROM (p_revision, p_digest) THEN
        RETURN 'binding_conflict';
    END IF;
    RETURN 'hold_' || observed.state;
END;
$$;

CREATE FUNCTION dwf.mark_unknown(p_claim uuid) RETURNS text
LANGUAGE plpgsql VOLATILE STRICT SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    UPDATE dwf.claims SET state = 'outcome_unknown'
      WHERE claim_id = p_claim AND state = 'claimed';
    IF FOUND THEN RETURN 'marked_fixture_unknown'; END IF;
    RETURN 'hold_no_change';
END;
$$;

CREATE FUNCTION dwf.reconcile_mock(p_recipient text, p_task text, p_generation integer,
    p_revision text, p_digest text, p_occurrence text, p_claim uuid,
    p_repository text, p_pr integer, p_body text, p_receipt text) RETURNS text
LANGUAGE plpgsql VOLATILE STRICT SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    observed dwf.claims%ROWTYPE;
BEGIN
    IF p_repository <> 'yulikkosik/economic-rf-2' OR p_pr <> 63
       OR p_body <> ('DOT-WAKE ' || p_task) OR length(p_receipt) NOT BETWEEN 6 AND 69
       OR left(p_receipt, 5) <> 'MOCK-' OR p_receipt ~ '[^A-Za-z0-9_-]' THEN
        RETURN 'receipt_mismatch';
    END IF;
    SELECT * INTO observed FROM dwf.claims WHERE claim_id = p_claim FOR UPDATE;
    IF NOT FOUND OR (observed.recipient, observed.task_id, observed.generation, observed.revision,
                     observed.approval_digest, observed.occurrence_id)
       IS DISTINCT FROM (p_recipient, p_task, p_generation, p_revision, p_digest, p_occurrence) THEN
        RETURN 'receipt_mismatch';
    END IF;
    IF observed.state = 'reconciled' THEN
        IF observed.receipt_id = p_receipt THEN RETURN 'already_reconciled'; END IF;
        RETURN 'receipt_mismatch';
    END IF;
    IF observed.state <> 'outcome_unknown' THEN RETURN 'hold_no_change'; END IF;
    UPDATE dwf.claims SET state = 'reconciled', receipt_id = p_receipt WHERE claim_id = p_claim;
    RETURN 'reconciled_mock_only';
EXCEPTION WHEN unique_violation THEN
    RETURN 'receipt_mismatch';
END;
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA dwf FROM PUBLIC;
GRANT EXECUTE ON FUNCTION dwf.try_claim(text,text,integer,text,text,text,uuid), dwf.mark_unknown(uuid)
  TO dwf_claim_api;
GRANT EXECUTE ON FUNCTION dwf.reconcile_mock(text,text,integer,text,text,text,uuid,text,integer,text,text)
  TO dwf_receipt_api;
COMMIT;
