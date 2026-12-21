-- Execute after scheduler.sql. Only a distinct trusted receipt writer may be
-- granted EXECUTE. That writer independently verifies event source and actual
-- Doti start. The receipt writer supplies the estimated completion, never due_at.
CREATE FUNCTION dot_auto_eta.advance_from_receipt(
 p_slot timestamptz, p_work_eta timestamptz, p_event text
) RETURNS TABLE(decision text, due_at timestamptz)
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,dot_auto_eta AS $$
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
REVOKE ALL ON FUNCTION dot_auto_eta.advance_from_receipt(timestamptz,timestamptz,text) FROM PUBLIC;
