-- PLT-011, ADR-0138 decision 4. Three things:
-- (1) A release that ends after its hold was charged its estimate keeps a trace: the release's row (`release_end`
--     'too_late') carries the amount charged (`est_cost`, `est_tokens`), the hold's agent and grant and when it was
--     charged (`charged_at`), once per hold. Written whether the release was written down and retried
--     (`settle_releases`) or was the gateway's own (`release_hold` now writes that row). `sweep` never prunes a row
--     with a trace. A release whose hold record is gone still ends 'missing', with no amount (it is not known).
-- (2) `write_off_release`: an administrator ends one due release by hand; who and why are required and kept with the
--     row, with the time and the login that ran it. An open hold ends free in the same transaction, as its release
--     would have (a call that never left costs nothing, Q-1040); it refuses while a charge or an owed item of that hold
--     shows the call left. A hold already charged keeps its charge and one trace (Q-1042). The gateway's login cannot
--     run it.
-- (3) `due_tenants` lists the tenants of the region with a charge due, waiting longest first, so the budget
--     housekeeper replays each with `settle_due` (unchanged: the same operation ids, so a charge lands once).
--     `backlog_age` also counts the unsettled charges still due, a charge or its usage event, and names the oldest
--     (charge id, tenant, stage, age from when it was written down), never an amount.
-- Run after 0007 by an administrator, stopping at the first error (psql -v ON_ERROR_STOP=1). It refuses a database that
-- is not at version 7, and runs in one transaction, so a run that breaks leaves version 7 as it was and can be run
-- again. Stop every gateway of the region first. The gateway's login gains `due_tenants`; `backlog_age` gains columns.
BEGIN;
GRANT gateway_budget_owner TO CURRENT_USER;
SET LOCAL ROLE gateway_budget_owner;
DO $$ BEGIN
  IF to_regclass('gateway_budget.schema_version') IS NULL
     OR (SELECT v.version FROM gateway_budget.schema_version v) IS DISTINCT FROM 7 THEN
    RAISE EXCEPTION 'the budget store is not at version 7, so 0008 does not apply';
  END IF;
END $$;
UPDATE gateway_budget.schema_version SET version = 8;

ALTER TABLE gateway_budget.unsettled DROP CONSTRAINT unsettled_release_end_check,
  ADD CONSTRAINT unsettled_release_end_check
    CHECK (release_end IN ('released', 'too_late', 'ended', 'missing', 'written_off')),
  ADD CHECK (release_end IS DISTINCT FROM 'written_off' OR written_off_at IS NOT NULL),
  ADD COLUMN charged_at timestamptz,  -- when the hold of a 'too_late' or 'written_off' release was charged its estimate
  ADD COLUMN written_off_login text,  -- the login that ran write_off_release (session_user), beside who decided
  ADD CHECK (charged_at IS NULL OR coalesce(release_end IN ('too_late', 'written_off'), false));
CREATE INDEX unsettled_due_age ON gateway_budget.unsettled (recorded_at) WHERE charge_due OR event_due;

-- The trace of a release that came after its hold `h` (locked by the caller) was charged its estimate, on the row
-- p_op; written once per hold, so one charge is never traced twice. Internal: release_hold and settle_releases.
CREATE FUNCTION gateway_budget.trace_too_late(p_op text, h gateway_budget.hold) RETURNS void LANGUAGE plpgsql
SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  UPDATE gateway_budget.unsettled x SET est_cost = h.cost, est_tokens = h.tokens, agent_id = h.agent_id,
      grant_id = h.grant_id, charged_at = h.ended_at
    WHERE x.charge_id = p_op AND x.hold_id = h.hold_id AND x.tenant_id = h.tenant_id AND x.release_end = 'too_late'
      AND x.charged_at IS NULL AND NOT EXISTS (SELECT FROM gateway_budget.unsettled z WHERE z.hold_id = h.hold_id AND z.tenant_id = h.tenant_id
                      AND z.charged_at IS NOT NULL);
END $$;

-- As in 0001, and a release that finds its hold charged its estimate writes its 'too_late' row with the trace.
CREATE OR REPLACE FUNCTION gateway_budget.release_hold(p_region text, p_hold_id text, p_tenant text, p_op text,
    OUT released boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE h gateway_budget.hold; v_found boolean;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  SELECT * INTO h FROM gateway_budget.hold x WHERE x.hold_id = p_hold_id AND x.tenant_id = p_tenant FOR UPDATE;
  v_found := FOUND;
  released := v_found AND (h.state = 'open' OR (h.state = 'released' AND h.op_id = p_op));
  IF released AND h.state = 'open' THEN
    DELETE FROM gateway_budget.hold_layer x WHERE x.hold_id = p_hold_id;
    UPDATE gateway_budget.hold x SET state = 'released', ended_at = clock_timestamp(), op_id = p_op
      WHERE x.hold_id = p_hold_id;
  ELSIF v_found AND h.state = 'expired' AND h.sent_at IS NOT NULL AND coalesce(p_op, '') <> '' THEN
    INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, est_tokens, late,
        charge_due, event_due, release_end)
      SELECT p_op, p_tenant, p_hold_id, 0, 0, 0, 0, false, false, false, 'too_late'
      WHERE NOT EXISTS (SELECT FROM gateway_budget.unsettled z WHERE z.hold_id = p_hold_id AND z.tenant_id = p_tenant
                        AND (z.release_end = 'too_late' OR z.charged_at IS NOT NULL))
      ON CONFLICT DO NOTHING;
    PERFORM gateway_budget.trace_too_late(p_op, h);
  END IF;
END $$;

-- As in 0005, and a release that ends 'too_late' keeps the trace.
CREATE OR REPLACE FUNCTION gateway_budget.settle_releases(p_region text, p_tenant text, p_limit integer) RETURNS void
LANGUAGE plpgsql SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE u record; h gateway_budget.hold; v_end text; v_locked boolean;
BEGIN
  FOR u IN SELECT x.charge_id, x.tenant_id, x.hold_id FROM gateway_budget.unsettled x
           WHERE x.release_due AND (p_tenant IS NULL OR x.tenant_id = p_tenant)
           ORDER BY x.tried_at NULLS FIRST, x.charge_id LIMIT p_limit FOR UPDATE SKIP LOCKED LOOP
    v_end := NULL;
    BEGIN
      SELECT * INTO h FROM gateway_budget.hold y WHERE y.hold_id = u.hold_id AND y.tenant_id = u.tenant_id
        FOR UPDATE SKIP LOCKED;
      v_locked := FOUND;
      IF NOT v_locked THEN
        IF NOT EXISTS (SELECT FROM gateway_budget.hold y WHERE y.hold_id = u.hold_id AND y.tenant_id = u.tenant_id) THEN
          v_end := 'missing';
        END IF;  -- else another transaction holds the hold: tried again later
      ELSIF (SELECT r.released FROM gateway_budget.release_hold(p_region, u.hold_id, u.tenant_id, u.charge_id) r) THEN
        v_end := 'released';
      ELSIF h.state = 'expired' AND h.sent_at IS NOT NULL THEN
        v_end := 'too_late';
      ELSE
        v_end := 'ended';
      END IF;
    EXCEPTION WHEN OTHERS THEN
      v_end := NULL;
      RAISE WARNING 'hold release % stays due: sqlstate %', u.charge_id, SQLSTATE;
    END;
    UPDATE gateway_budget.unsettled x SET tried_at = clock_timestamp(), release_due = v_end IS NULL,
        release_end = v_end
      WHERE x.charge_id = u.charge_id;
    IF v_end = 'too_late' THEN
      PERFORM gateway_budget.trace_too_late(u.charge_id, h);  -- h is still locked by this transaction
    END IF;
  END LOOP;
END $$;

-- Administrators only (README): ends one due release by hand, never granted to the gateway's role. Who decided and why
-- are required and kept with the row, with the time, the login that ran it (session_user) and the hold's amount and ids
-- while its record exists; the row is never pruned (written_off_at). One transaction: the release row, then its hold,
-- never waited for (a hold another transaction holds is an error 55P03: run it again). By the state of the hold:
-- open: it ends free with this release's operation id, as the release would have (so a repeat of that release answers
-- released), unless a charge or an owed item of that hold shows its call left (error 55000, nothing changes);
-- already charged its estimate: the charge stays (nothing is given back, Q-1042) and the row keeps the trace, once per
-- hold; ended otherwise: nothing changes; no record: nothing to change. Answers released, charged, ended or missing,
-- and not_due when the release is not due (landed, ended or written off meanwhile), which changes nothing.
CREATE FUNCTION gateway_budget.write_off_release(p_region text, p_op text, p_by text, p_reason text, OUT outcome text)
LANGUAGE plpgsql SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE u gateway_budget.unsettled; h gateway_budget.hold;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF coalesce(btrim(p_by), '') = '' OR coalesce(btrim(p_reason), '') = '' THEN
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

-- Up to p_limit tenants of the region with a charge due that does not wait for a person (hold_missing), those with a
-- row never tried first, then the longest since a try, then the oldest, over every due row of the region. A tenant
-- whose due rows a replay holds right now is skipped, never waited for. Gives tenant ids only; the caller replays each
-- tenant with settle_due, each in its own transaction.
CREATE FUNCTION gateway_budget.due_tenants(p_region text, p_limit integer) RETURNS SETOF text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE t record; v_n integer := 0;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 1000 THEN
    RAISE EXCEPTION 'bad limit' USING ERRCODE = '22023';
  END IF;
  FOR t IN SELECT y.tenant_id FROM gateway_budget.unsettled y WHERE y.charge_due AND NOT y.hold_missing
           GROUP BY y.tenant_id
           ORDER BY bool_or(y.tried_at IS NULL) DESC, min(y.tried_at), min(y.recorded_at), y.tenant_id LOOP
    PERFORM FROM gateway_budget.unsettled y WHERE y.tenant_id = t.tenant_id AND y.charge_due AND NOT y.hold_missing
      LIMIT 1 FOR KEY SHARE SKIP LOCKED;
    IF FOUND THEN
      RETURN NEXT t.tenant_id;
      v_n := v_n + 1;
      EXIT WHEN v_n >= p_limit;
    END IF;
  END LOOP;
END $$;

-- As in 0007, plus the unsettled charges still due (a charge, or its usage event): how many, and the oldest by when it
-- was written down (never by a try), with its stage: stuck (it waits for a person, hold_missing), commit (the charge is
-- due) or meter (only its usage event is due). Ids, ages, counts and stages only, of any tenant of the region.
DROP FUNCTION gateway_budget.backlog_age(text);
CREATE FUNCTION gateway_budget.backlog_age(p_region text, OUT owed bigint, OUT owed_age_s double precision,
    OUT owed_id text, OUT owed_kind text, OUT owed_tenant text, OUT releases_due bigint,
    OUT release_age_s double precision, OUT release_op text, OUT release_hold text, OUT release_tenant text,
    OUT charges_due bigint, OUT due_age_s double precision, OUT due_charge text, OUT due_tenant text,
    OUT due_stage text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  SELECT count(*) INTO owed FROM gateway_budget.owed;
  SELECT extract(epoch FROM clock_timestamp() - o.owed_at), o.owed_id, o.kind, o.tenant_id
    INTO owed_age_s, owed_id, owed_kind, owed_tenant
    FROM gateway_budget.owed o ORDER BY o.owed_at, o.owed_id, o.kind LIMIT 1;
  SELECT count(*) INTO releases_due FROM gateway_budget.unsettled u WHERE u.release_due;
  SELECT extract(epoch FROM clock_timestamp() - u.recorded_at), u.charge_id, u.hold_id, u.tenant_id
    INTO release_age_s, release_op, release_hold, release_tenant
    FROM gateway_budget.unsettled u WHERE u.release_due ORDER BY u.recorded_at, u.charge_id LIMIT 1;
  SELECT count(*) INTO charges_due FROM gateway_budget.unsettled u WHERE u.charge_due OR u.event_due;
  SELECT extract(epoch FROM clock_timestamp() - u.recorded_at), u.charge_id, u.tenant_id,
      CASE WHEN u.hold_missing THEN 'stuck' WHEN u.charge_due THEN 'commit' ELSE 'meter' END
    INTO due_age_s, due_charge, due_tenant, due_stage
    FROM gateway_budget.unsettled u WHERE u.charge_due OR u.event_due ORDER BY u.recorded_at, u.charge_id LIMIT 1;
END $$;

-- As in 0006, with one condition added (marked 0008): a row that keeps a trace (charged_at) is never pruned.
CREATE OR REPLACE FUNCTION gateway_budget.sweep(p_region text, p_retention interval, p_keep interval) RETURNS SETOF text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE l record; v_now timestamptz; v_ids text[]; v_sent text[];
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  PERFORM gateway_budget.settle_releases(p_region, NULL, 50);
  DELETE FROM gateway_budget.unsettled d WHERE d.charge_id IN (
    SELECT x.charge_id FROM gateway_budget.unsettled x
    WHERE x.finished_at < clock_timestamp() - greatest(p_keep, interval '7 days')
      AND NOT (x.charge_due OR x.event_due OR x.release_due) AND x.written_off_at IS NULL AND x.event_written_at IS NULL
      AND x.charged_at IS NULL  -- 0008: a trace is never pruned
      AND NOT EXISTS (SELECT FROM gateway_budget.owed o WHERE o.owed_id = coalesce(x.hold_id, x.charge_id))
    ORDER BY x.finished_at LIMIT 1000 FOR UPDATE SKIP LOCKED);
  DELETE FROM gateway_budget.hold d WHERE d.hold_id IN (
    SELECT x.hold_id FROM gateway_budget.hold x
    WHERE x.state <> 'open' AND x.ended_at < clock_timestamp() - greatest(p_retention, interval '5 minutes')
      AND NOT EXISTS (SELECT FROM gateway_budget.unsettled u WHERE coalesce(u.hold_id, u.charge_id) = x.hold_id
                      AND u.charge_due)
    ORDER BY x.ended_at LIMIT 1000 FOR UPDATE SKIP LOCKED);
  v_now := clock_timestamp();
  SELECT coalesce(array_agg(x.hold_id), '{}'), coalesce(array_agg(x.hold_id) FILTER (WHERE x.sent_at IS NOT NULL), '{}')
    INTO v_ids, v_sent
    FROM (SELECT y.hold_id, y.sent_at FROM gateway_budget.hold y WHERE y.state = 'open' AND y.expires_at <= v_now
            AND NOT EXISTS (SELECT FROM gateway_budget.unsettled u WHERE u.tenant_id = y.tenant_id
                            AND u.hold_id = y.hold_id AND u.release_due)
          ORDER BY y.expires_at LIMIT 1000 FOR UPDATE SKIP LOCKED) x;
  -- 0006: each sent hold charged below owes its alert, before any layer lock is taken (same transaction).
  PERFORM gateway_budget.owe_estimate_charged(v_sent);
  FOR l IN SELECT * FROM (SELECT DISTINCT y.kind, y.owner_id, y.layer_id FROM gateway_budget.hold_layer y
                          WHERE y.hold_id = ANY (v_sent)) z
           ORDER BY gateway_budget.lock_rank(z.kind), z.owner_id, z.layer_id LOOP
    PERFORM gateway_budget.lock_layer(l.kind, l.owner_id, l.layer_id);
  END LOOP;
  UPDATE gateway_budget.layer x SET spent_cost = x.spent_cost + s.c, spent_tokens = x.spent_tokens + s.t
    FROM (SELECT y.kind, y.owner_id, y.layer_id, sum(y.cost) AS c, sum(y.tokens) AS t
          FROM gateway_budget.hold_layer y WHERE y.hold_id = ANY (v_sent) GROUP BY 1, 2, 3) s
    WHERE x.kind = s.kind AND x.owner_id = s.owner_id AND x.layer_id = s.layer_id;
  INSERT INTO gateway_budget.attribution AS a (tenant_id, dim, id, cost, tokens)
    SELECT x.tenant_id, d.dim, d.id, sum(x.cost), sum(x.tokens)
    FROM gateway_budget.hold x CROSS JOIN LATERAL (VALUES ('agent', x.agent_id), ('grant', x.grant_id)) AS d (dim, id)
    WHERE x.hold_id = ANY (v_sent) AND d.id IS NOT NULL GROUP BY 1, 2, 3
    ON CONFLICT (tenant_id, dim, id) DO UPDATE SET cost = a.cost + excluded.cost, tokens = a.tokens + excluded.tokens;
  -- Charged: they stop counting as held. The rows stay for a late commit, which locks their layers.
  UPDATE gateway_budget.hold_layer y SET expires_at = x.expires_at FROM gateway_budget.hold x
    WHERE x.hold_id = y.hold_id AND y.hold_id = ANY (v_sent);
  RETURN QUERY UPDATE gateway_budget.hold d SET state = 'expired', ended_at = v_now WHERE d.hold_id = ANY (v_ids)
    RETURNING d.hold_id;
END $$;

REVOKE ALL ON FUNCTION gateway_budget.trace_too_late, gateway_budget.write_off_release, gateway_budget.due_tenants,
  gateway_budget.backlog_age FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_budget.due_tenants, gateway_budget.backlog_age TO gateway_budget_runtime;
COMMIT;
