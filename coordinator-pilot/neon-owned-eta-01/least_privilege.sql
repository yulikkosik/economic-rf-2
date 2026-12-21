CREATE ROLE dot_eta_exec_owner NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

CREATE ROLE dot_eta_worker_cap NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

CREATE ROLE dot_eta_receipt_cap NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

GRANT dot_eta_exec_owner TO CURRENT_USER;

GRANT USAGE, CREATE ON SCHEMA dot_auto_eta TO dot_eta_exec_owner;

GRANT SELECT,UPDATE ON dot_auto_eta.cursor_state TO dot_eta_exec_owner;

GRANT SELECT,INSERT ON dot_auto_eta.attempt TO dot_eta_exec_owner;

CREATE OR REPLACE FUNCTION dot_auto_eta.try_claim(p_tick timestamptz)
RETURNS TABLE(decision text, next_at timestamptz, owner_event text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, dot_auto_eta AS $$
DECLARE
  p dot_auto_eta.cursor_state%ROWTYPE;
  n timestamptz := clock_timestamp();
BEGIN
  IF p_tick IS NULL OR date_trunc('minute',p_tick AT TIME ZONE 'UTC') <> p_tick AT TIME ZONE 'UTC'
     OR p_tick > n OR n-p_tick > interval '90 seconds' THEN
    RETURN QUERY SELECT 'invalid_tick'::text,NULL::timestamptz,NULL::text; RETURN;
  END IF;
  SELECT * INTO p FROM dot_auto_eta.cursor_state WHERE singleton FOR UPDATE;
  IF NOT FOUND THEN
    RETURN QUERY SELECT 'no_plan'::text,NULL::timestamptz,NULL::text; RETURN;
  END IF;
  n := clock_timestamp();
  IF p_tick > n OR n-p_tick > interval '90 seconds' THEN
    RETURN QUERY SELECT 'invalid_tick'::text,NULL::timestamptz,NULL::text; RETURN;
  END IF;
  IF p_tick <> p.due_at THEN
    RETURN QUERY SELECT CASE WHEN p_tick < p.due_at THEN 'waiting' ELSE 'missed_no_replay' END,p.due_at,p.parent_event; RETURN;
  END IF;
  -- The same serialized cursor lock covers competing ticks and different candidate slots.
  IF EXISTS(SELECT 1 FROM dot_auto_eta.attempt AS t WHERE t.due_at=p.due_at OR t.parent_event=p.parent_event) THEN
    RETURN QUERY SELECT 'already_claimed'::text,p.due_at,p.parent_event; RETURN;
  END IF;
  IF 2 <= (SELECT count(*) FROM dot_auto_eta.attempt AS t WHERE t.claimed_at > n-interval '1 hour' AND t.claimed_at <= n) THEN
    RETURN QUERY SELECT 'quota_hold'::text,p.due_at,p.parent_event; RETURN;
  END IF;
  INSERT INTO dot_auto_eta.attempt VALUES (p.due_at,p.parent_event,n);
  RETURN QUERY SELECT 'claimed'::text,p.due_at,p.parent_event;
END $$;

CREATE OR REPLACE FUNCTION dot_auto_eta.advance_from_receipt(
 p_slot timestamptz, p_work_eta timestamptz, p_event text
) RETURNS TABLE(decision text, due_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,dot_auto_eta AS $$
DECLARE p dot_auto_eta.cursor_state%ROWTYPE;
BEGIN
 IF p_slot IS NULL OR p_work_eta IS NULL OR p_event IS NULL
    OR p_event !~ '^[A-Za-z0-9_:-]{1,180}$'
    OR p_work_eta < p_slot OR p_slot > clock_timestamp()
    OR date_trunc('minute',p_slot AT TIME ZONE 'UTC') <> p_slot AT TIME ZONE 'UTC'
    OR date_trunc('minute',p_work_eta AT TIME ZONE 'UTC') <> p_work_eta AT TIME ZONE 'UTC' THEN
   RETURN QUERY SELECT 'invalid_receipt'::text,NULL::timestamptz; RETURN;
 END IF;
 SELECT * INTO p FROM dot_auto_eta.cursor_state WHERE singleton FOR UPDATE;
 IF NOT FOUND THEN RETURN QUERY SELECT 'no_seed'::text,NULL::timestamptz; RETURN; END IF;
 IF p.parent_event = p_event AND p.parent_slot=p_slot AND p.work_eta=p_work_eta THEN
   RETURN QUERY SELECT 'already_planned'::text,p.due_at; RETURN;
 END IF;
 IF p_slot <> p.due_at OR p_slot <= p.parent_slot OR p_event = p.parent_event
    OR NOT EXISTS(SELECT 1 FROM dot_auto_eta.attempt a
                   WHERE a.due_at=p_slot AND a.parent_event=p.parent_event) THEN
   RETURN QUERY SELECT 'unconfirmed_parent'::text,NULL::timestamptz; RETURN;
 END IF;
 IF least(p_work_eta+interval '1 minute',p_slot+interval '10 minutes') <= clock_timestamp() THEN
   RETURN QUERY SELECT 'missed_no_replay'::text,NULL::timestamptz; RETURN;
 END IF;
 UPDATE dot_auto_eta.cursor_state x
   SET parent_slot=p_slot,work_eta=p_work_eta,parent_event=p_event
   WHERE singleton RETURNING x.due_at INTO p.due_at;
 RETURN QUERY SELECT 'planned'::text,p.due_at;
END $$;

ALTER FUNCTION dot_auto_eta.try_claim(timestamptz) OWNER TO dot_eta_exec_owner;

ALTER FUNCTION dot_auto_eta.advance_from_receipt(timestamptz,timestamptz,text) OWNER TO dot_eta_exec_owner;

REVOKE CREATE ON SCHEMA dot_auto_eta FROM dot_eta_exec_owner;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA dot_auto_eta FROM PUBLIC;

GRANT USAGE ON SCHEMA dot_auto_eta TO dot_eta_worker_cap, dot_eta_receipt_cap;

GRANT EXECUTE ON FUNCTION dot_auto_eta.try_claim(timestamptz) TO dot_eta_worker_cap;

GRANT EXECUTE ON FUNCTION dot_auto_eta.advance_from_receipt(timestamptz,timestamptz,text) TO dot_eta_receipt_cap;
