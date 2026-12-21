-- Neon-owned ETA planner. Apply only to a reviewed isolated branch before any worker binding.
-- No HTTP calls or credentials. Advisory scheduling does not create a Dot session.
CREATE SCHEMA dot_auto_eta;
REVOKE ALL ON SCHEMA dot_auto_eta FROM PUBLIC;

CREATE TABLE dot_auto_eta.cursor_state(
  singleton boolean PRIMARY KEY CHECK(singleton),
  parent_slot timestamptz NOT NULL,
  work_eta timestamptz NOT NULL,
  parent_event text NOT NULL CHECK(length(parent_event) BETWEEN 1 AND 180),
  due_at timestamptz GENERATED ALWAYS AS
    ((least((work_eta AT TIME ZONE 'UTC') + interval '1 minute', (parent_slot AT TIME ZONE 'UTC') + interval '10 minutes') AT TIME ZONE 'UTC')) STORED,
  CHECK(work_eta >= parent_slot),
  CHECK(date_trunc('minute',parent_slot AT TIME ZONE 'UTC') = parent_slot AT TIME ZONE 'UTC'),
  CHECK(date_trunc('minute',work_eta AT TIME ZONE 'UTC') = work_eta AT TIME ZONE 'UTC')
);
-- Include attempts, not only acknowledged sends. An uncertain send consumes allowance.
CREATE TABLE dot_auto_eta.attempt(
  due_at timestamptz PRIMARY KEY,
  parent_event text UNIQUE NOT NULL,
  claimed_at timestamptz NOT NULL
);
REVOKE ALL ON ALL TABLES IN SCHEMA dot_auto_eta FROM PUBLIC;

-- Call once only from the authenticated Neon scheduler trigger.
-- Dispatcher must authenticate the scheduler event, verify parent delivery evidence, and use an independently reviewed writer identity.
CREATE FUNCTION dot_auto_eta.try_claim(p_tick timestamptz)
RETURNS TABLE(decision text, next_at timestamptz, owner_event text)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, dot_auto_eta AS $$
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
REVOKE ALL ON FUNCTION dot_auto_eta.try_claim(timestamptz) FROM PUBLIC;
