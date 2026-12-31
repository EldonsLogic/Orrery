-- PLT-011, ADR-0138 decision 4. Two things, no new right for the gateway's login and no signature changed:
-- (1) The administrator steps (`write_off_release` of 0008 and `write_off` of 0004) refuse a "who" or "why" that only
--     looks filled in: empty, or made only of control characters, white space (tab, new line, no-break space and the
--     other Unicode spaces) and characters that show nothing (zero-width characters, joiners, direction marks, the soft
--     hyphen, variation selectors and the other default-ignorable characters, the Hangul fillers, the braille blank). By code point, so it does not depend on the database's locale.
-- (2) `due_tenants` lists a tenant none of whose due charges was tried yet first, then the one whose due charges have
--     waited longest since a try, then the oldest.
-- Run after 0008 by an administrator, stopping at the first error (psql -v ON_ERROR_STOP=1). It refuses a database that
-- is not at version 8, and runs in one transaction, so a run that breaks leaves version 8 as it was and can be run
-- again. Stop every gateway of the region first.
BEGIN;
GRANT gateway_budget_owner TO CURRENT_USER;
SET LOCAL ROLE gateway_budget_owner;
DO $$ BEGIN
  IF to_regclass('gateway_budget.schema_version') IS NULL
     OR (SELECT v.version FROM gateway_budget.schema_version v) IS DISTINCT FROM 8 THEN
    RAISE EXCEPTION 'the budget store is not at version 8, so 0009 does not apply';
  END IF;
END $$;
UPDATE gateway_budget.schema_version SET version = 9;

-- True when p_text is NULL or shows nothing: only control characters, Unicode white space, default-ignorable characters,
-- the Hangul fillers and the braille blank. Administrators only (never granted).
CREATE FUNCTION gateway_budget.looks_blank(p_text text) RETURNS boolean LANGUAGE sql IMMUTABLE
SET search_path = pg_catalog, pg_temp AS $$
  SELECT p_text IS NULL OR (p_text COLLATE "C") ~ ('^[' ||
    U&'\0001-\0020\007F-\00A0\00AD\034F\061C\115F\1160\1680\17B4\17B5\180B-\180F\2000-\200F\2028-\202F' ||
    U&'\205F-\206F\2800\3000\3164\FE00-\FE0F\FEFF\FFA0\FFF0-\FFF8\+01BCA0-\+01BCA3\+01D173-\+01D17A' ||
    U&'\+0E0000-\+0E0FFF' || ']*$')
$$;

-- As in 0004, with the blank test of (1).
CREATE OR REPLACE FUNCTION gateway_budget.write_off(p_charge_id text, p_by text, p_reason text, OUT done boolean)
LANGUAGE plpgsql SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  IF gateway_budget.looks_blank(p_by) OR gateway_budget.looks_blank(p_reason) THEN
    RAISE EXCEPTION 'write_off needs who decided and why';
  END IF;
  IF EXISTS (SELECT FROM gateway_budget.unsettled x WHERE x.charge_id = p_charge_id AND x.event_due) THEN
    RAISE EXCEPTION 'the usage event of this charge is still due: write it first (event_written)';
  END IF;
  UPDATE gateway_budget.unsettled x SET charge_due = false, written_off_at = clock_timestamp(), written_off_by = p_by,
      written_off_reason = p_reason
    WHERE x.charge_id = p_charge_id AND x.charge_due;
  done := FOUND;
END $$;

-- As in 0008, with the blank test of (1).
CREATE OR REPLACE FUNCTION gateway_budget.write_off_release(p_region text, p_op text, p_by text, p_reason text,
    OUT outcome text)
LANGUAGE plpgsql SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE u gateway_budget.unsettled; h gateway_budget.hold;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF gateway_budget.looks_blank(p_by) OR gateway_budget.looks_blank(p_reason) THEN
    RAISE EXCEPTION 'write_off_release needs who decided and why';
  END IF;
  SELECT * INTO u FROM gateway_budget.unsettled x WHERE x.charge_id = p_op AND x.release_due FOR UPDATE;
  IF NOT FOUND THEN
    outcome := 'not_due';
    RETURN;
  END IF;
  SELECT * INTO h FROM gateway_budget.hold x WHERE x.hold_id = u.hold_id AND x.tenant_id = u.tenant_id
    FOR UPDATE NOWAIT;
  IF NOT FOUND THEN
    outcome := 'missing';
  ELSIF h.state = 'open' THEN
    IF EXISTS (SELECT FROM gateway_budget.unsettled z WHERE z.hold_id = h.hold_id AND z.tenant_id = h.tenant_id
               AND NOT z.release_due AND z.release_end IS NULL)
       OR EXISTS (SELECT FROM gateway_budget.owed o WHERE o.owed_id = h.hold_id AND o.tenant_id = h.tenant_id) THEN
      RAISE EXCEPTION 'the hold has a charge or an owed item, so its call left' USING ERRCODE = '55000';
    END IF;
    IF NOT (SELECT r.released FROM gateway_budget.release_hold(p_region, h.hold_id, h.tenant_id, p_op) r) THEN
      RAISE EXCEPTION 'the open hold was not released';
    END IF;
    outcome := 'released';
  ELSIF h.state = 'released' AND h.op_id = p_op THEN
    outcome := 'released';  -- this release had landed, its answer lost
  ELSIF h.state = 'expired' AND h.sent_at IS NOT NULL THEN
    outcome := 'charged';
  ELSE
    outcome := 'ended';
  END IF;
  UPDATE gateway_budget.unsettled x SET release_due = false, release_end = 'written_off',
      written_off_at = clock_timestamp(), written_off_by = p_by, written_off_reason = p_reason,
      written_off_login = session_user,
      est_cost = coalesce(h.cost, x.est_cost), est_tokens = coalesce(h.tokens, x.est_tokens),
      agent_id = coalesce(h.agent_id, x.agent_id), grant_id = coalesce(h.grant_id, x.grant_id),
      charged_at = CASE WHEN outcome = 'charged' AND NOT EXISTS (
          SELECT FROM gateway_budget.unsettled z WHERE z.hold_id = h.hold_id AND z.tenant_id = h.tenant_id
          AND z.charged_at IS NOT NULL) THEN h.ended_at END
    WHERE x.charge_id = p_op;
END $$;

-- As in 0008, ordered as (2): min(tried_at) is NULL only for a tenant none of whose due rows was tried.
CREATE OR REPLACE FUNCTION gateway_budget.due_tenants(p_region text, p_limit integer) RETURNS SETOF text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE t record; v_n integer := 0;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 1000 THEN
    RAISE EXCEPTION 'bad limit' USING ERRCODE = '22023';
  END IF;
  FOR t IN SELECT y.tenant_id FROM gateway_budget.unsettled y WHERE y.charge_due AND NOT y.hold_missing
           GROUP BY y.tenant_id
           ORDER BY min(y.tried_at) NULLS FIRST, min(y.recorded_at), y.tenant_id LOOP
    PERFORM FROM gateway_budget.unsettled y WHERE y.tenant_id = t.tenant_id AND y.charge_due AND NOT y.hold_missing
      LIMIT 1 FOR KEY SHARE SKIP LOCKED;
    IF FOUND THEN
      RETURN NEXT t.tenant_id;
      v_n := v_n + 1;
      EXIT WHEN v_n >= p_limit;
    END IF;
  END LOOP;
END $$;

-- The rights, stated again exactly: the gateway's login may run due_tenants, never the administrator steps or the
-- blank test; PUBLIC runs none of them.
REVOKE ALL ON FUNCTION gateway_budget.looks_blank, gateway_budget.write_off, gateway_budget.write_off_release,
  gateway_budget.due_tenants FROM PUBLIC;
REVOKE ALL ON FUNCTION gateway_budget.looks_blank, gateway_budget.write_off, gateway_budget.write_off_release
  FROM gateway_budget_runtime;
GRANT EXECUTE ON FUNCTION gateway_budget.due_tenants TO gateway_budget_runtime;
COMMIT;
