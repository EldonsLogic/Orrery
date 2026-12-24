-- PLT-011 slice B, ADR-0138 decision 4: an operation the gateway could not finish after a call was sent (a commit or a
-- charge without a hold whose write failed, or a usage event that was not written) is kept here for its tenant. While
-- one is due, every gateway process of the region refuses that tenant's new reservations (status 'latched' from
-- reserve_unless_latched, which replaces reserve for the gateway's role); other
-- tenants go on. Run after 0002 by an administrator, stopping at the first error (psql -v ON_ERROR_STOP=1). It refuses
-- a database that is not at version 2. Stop every gateway of the region first.
-- Settling replays the original operation with its original id (commit_hold's p_op, or charge_unreserved's hold id), so
-- it lands once: a repeat of an operation that did land gets its stored answer. Lock order: unsettled row, then as in
-- commit_hold (hold, then layers).
BEGIN;
GRANT gateway_budget_owner TO CURRENT_USER;
SET LOCAL ROLE gateway_budget_owner;
DO $$ BEGIN
  IF to_regclass('gateway_budget.schema_version') IS NULL THEN
    RAISE EXCEPTION 'the budget store is not at version 2, so 0003 does not apply';
  END IF;
  IF (SELECT v.version FROM gateway_budget.schema_version v) IS DISTINCT FROM 2 THEN
    RAISE EXCEPTION 'the budget store is not at version 2, so 0003 does not apply';
  END IF;
END $$;
UPDATE gateway_budget.schema_version SET version = 3;

-- charge_due until the operation has landed, event_due until its usage event is written. A finished row is kept, so a
-- late repeat of the same record (a process that lost the first answer) never latches or charges again.
CREATE TABLE gateway_budget.unsettled (
  charge_id text PRIMARY KEY CHECK (charge_id <> ''),
  tenant_id text NOT NULL CHECK (tenant_id <> ''),
  hold_id text,  -- the hold to commit; NULL for a charge without a hold, whose hold record is charge_id
  cost bigint NOT NULL CHECK (cost >= 0),
  tokens bigint NOT NULL CHECK (tokens >= 0),
  est_cost bigint NOT NULL CHECK (est_cost >= 0),  -- the hold's estimate (0 without a hold)
  est_tokens bigint NOT NULL CHECK (est_tokens >= 0),
  kinds text[], ids text[], max_cost bigint[], max_tokens bigint[],  -- the layers of a charge without a hold
  agent_id text,
  grant_id text,
  late boolean NOT NULL,
  call_id text,
  charge_due boolean NOT NULL,
  event_due boolean NOT NULL,
  hold_missing boolean NOT NULL DEFAULT false,  -- record gone, the operation may have landed: an operator decides
  -- The meter.ai_usage event, only while it is owed (no prompt or output text; it holds actor and correlation ids).
  event jsonb CHECK (event IS NULL OR event_due),
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  tried_at timestamptz,  -- last replay, so rows that keep failing go last and never starve the others
  written_off_at timestamptz,
  written_off_by text,  -- who decided by hand, and why (write_off)
  written_off_reason text
);
CREATE INDEX unsettled_due ON gateway_budget.unsettled (tenant_id, charge_id) WHERE charge_due OR event_due;
CREATE INDEX unsettled_hold ON gateway_budget.unsettled ((coalesce(hold_id, charge_id))) WHERE charge_due;

-- sweep never prunes the record of a hold whose operation is still due: settling needs its stored answer.
CREATE FUNCTION gateway_budget.keep_due_hold() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  IF EXISTS (SELECT FROM gateway_budget.unsettled u WHERE coalesce(u.hold_id, u.charge_id) = OLD.hold_id
             AND u.charge_due) THEN
    RETURN NULL;
  END IF;
  RETURN OLD;
END $$;
CREATE TRIGGER keep_due_hold BEFORE DELETE ON gateway_budget.hold
  FOR EACH ROW EXECUTE FUNCTION gateway_budget.keep_due_hold();

-- Idempotent on charge_id: a repeat with the same content answers whether it is still due; other content is an error.
-- A hold of another tenant is refused, so no tenant's record can charge another's hold. p_age is how long ago the
-- operation was first tried: a charge without a hold whose record is missing never landed if that is under 4 minutes
-- (sweep prunes an ended record 5 minutes after it ended at the earliest); older, it may have landed and been pruned,
-- so it is not replayed (hold_missing) and an administrator decides.
CREATE FUNCTION gateway_budget.record_unsettled(p_region text, p_charge_id text, p_tenant text, p_hold_id text,
    p_cost bigint, p_tokens bigint, p_est_cost bigint, p_est_tokens bigint, p_kinds text[], p_ids text[],
    p_max_cost bigint[], p_max_tokens bigint[], p_agent text, p_grant text, p_late boolean, p_call_id text,
    p_charge_due boolean, p_event_due boolean, p_event jsonb, p_age interval, OUT due boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE u gateway_budget.unsettled; v_owner text;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF coalesce(p_charge_id, '') = '' OR coalesce(p_tenant, '') = ''
     OR num_nulls(p_cost, p_tokens, p_est_cost, p_est_tokens, p_late, p_charge_due, p_event_due, p_age) > 0
     OR least(p_cost, p_tokens, p_est_cost, p_est_tokens) < 0 OR NOT (p_charge_due OR p_event_due) THEN
    RAISE EXCEPTION 'bad unsettled charge' USING ERRCODE = '22023';  -- content, never an outage (budget_postgres)
  END IF;
  IF p_hold_id IS NULL THEN
    PERFORM gateway_budget.check_layers(p_kinds, p_ids, p_max_cost, p_max_tokens);
  ELSIF num_nonnulls(p_kinds, p_ids, p_max_cost, p_max_tokens) > 0 THEN
    RAISE EXCEPTION 'bad unsettled charge' USING ERRCODE = '22023';
  END IF;
  INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, est_tokens, kinds, ids,
      max_cost, max_tokens, agent_id, grant_id, late, call_id, charge_due, event_due, event)
    VALUES (p_charge_id, p_tenant, p_hold_id, p_cost, p_tokens, p_est_cost, p_est_tokens, p_kinds, p_ids, p_max_cost,
            p_max_tokens, p_agent, p_grant, p_late, p_call_id, p_charge_due, p_event_due,
            CASE WHEN p_event_due THEN p_event END)
    ON CONFLICT DO NOTHING;
  IF NOT FOUND THEN
    SELECT * INTO STRICT u FROM gateway_budget.unsettled x WHERE x.charge_id = p_charge_id;
    IF (u.tenant_id, u.hold_id, u.cost, u.tokens, u.est_cost, u.est_tokens, u.kinds, u.ids, u.max_cost, u.max_tokens,
        u.agent_id, u.grant_id, u.late, u.call_id)
       IS DISTINCT FROM (p_tenant, p_hold_id, p_cost, p_tokens, p_est_cost, p_est_tokens, p_kinds, p_ids, p_max_cost,
                         p_max_tokens, p_agent, p_grant, p_late, p_call_id) THEN
      RAISE EXCEPTION 'charge id already used' USING ERRCODE = '22023';
    END IF;
    due := u.charge_due OR u.event_due;
    RETURN;
  END IF;
  -- Locks the hold record against a concurrent prune until this row is visible to the trigger above.
  SELECT x.tenant_id INTO v_owner FROM gateway_budget.hold x WHERE x.hold_id = coalesce(p_hold_id, p_charge_id)
    FOR KEY SHARE;
  IF FOUND AND v_owner <> p_tenant THEN
    RAISE EXCEPTION 'the hold belongs to another tenant' USING ERRCODE = '22023';
  END IF;
  IF NOT FOUND AND p_hold_id IS NULL AND p_charge_due AND p_age >= interval '4 minutes' THEN
    UPDATE gateway_budget.unsettled x SET hold_missing = true WHERE x.charge_id = p_charge_id;
  END IF;
  due := true;
END $$;

-- Replays the tenant's due operations (at most 100 per call, those tried longest ago first, so rows that keep failing
-- never starve the rest) with their original ids, each in its own subtransaction (one that fails stays due and the next
-- is still tried), then returns the tenant's rows still due. The ids are picked without a lock, then locked in id order.
-- Everything is locked first in the global order (these rows, then their holds, then their layers by rank, as sweep
-- does), so a replay never takes a hold after a layer. Two callers queue on the row lock; the second finds the row no
-- longer due. No hold record for a commit: within the estimate nothing more is owed (the hold was committed by this
-- operation, or charged its estimate, then pruned); above it the row stays due (hold_missing) for an administrator.
CREATE FUNCTION gateway_budget.settle_due(p_region text, p_tenant text) RETURNS SETOF gateway_budget.unsettled
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE u gateway_budget.unsettled; l record; v_ids text[]; v_status text;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  SELECT coalesce(array_agg(x.charge_id), '{}') INTO v_ids
    FROM (SELECT y.charge_id FROM gateway_budget.unsettled y
          WHERE y.tenant_id = p_tenant AND y.charge_due AND NOT y.hold_missing
            AND y.charge_id = ANY (ARRAY(SELECT z.charge_id FROM gateway_budget.unsettled z
                                         WHERE z.tenant_id = p_tenant AND z.charge_due AND NOT z.hold_missing
                                         ORDER BY z.tried_at NULLS FIRST, z.charge_id LIMIT 100))
          ORDER BY y.charge_id FOR UPDATE) x;
  PERFORM FROM gateway_budget.hold h
    WHERE h.hold_id IN (SELECT coalesce(y.hold_id, y.charge_id) FROM gateway_budget.unsettled y
                        WHERE y.charge_id = ANY (v_ids))
    ORDER BY h.hold_id FOR UPDATE;
  FOR l IN SELECT * FROM (
             SELECT DISTINCT z.kind, z.owner_id, z.layer_id FROM (
               SELECT y.kind, y.owner_id, y.layer_id FROM gateway_budget.hold_layer y
                 JOIN gateway_budget.unsettled q ON q.hold_id = y.hold_id WHERE q.charge_id = ANY (v_ids)
               UNION ALL
               SELECT o.kind, o.owner_id, o.layer_id FROM gateway_budget.unsettled q
                 CROSS JOIN LATERAL gateway_budget.layers_of(q.tenant_id, q.kinds, q.ids, q.max_cost, q.max_tokens) o
                 WHERE q.charge_id = ANY (v_ids) AND q.hold_id IS NULL) z) w
           ORDER BY gateway_budget.lock_rank(w.kind), w.owner_id, w.layer_id LOOP
    PERFORM gateway_budget.lock_layer(l.kind, l.owner_id, l.layer_id);
  END LOOP;
  FOR u IN SELECT * FROM gateway_budget.unsettled y WHERE y.charge_id = ANY (v_ids) ORDER BY y.charge_id LOOP
    BEGIN
      IF u.hold_id IS NULL THEN
        SELECT c.status INTO v_status FROM gateway_budget.charge_unreserved(p_region, u.charge_id, u.tenant_id,
          u.kinds, u.ids, u.max_cost, u.max_tokens, u.cost, u.tokens, u.agent_id, u.grant_id, u.late) c;
      ELSE
        SELECT c.status INTO v_status FROM gateway_budget.commit_hold(p_region, u.hold_id, u.tenant_id, u.charge_id,
          u.cost, u.tokens) c;
      END IF;
    EXCEPTION WHEN OTHERS THEN
      v_status := 'failed';
      RAISE WARNING 'unsettled charge % stays due: sqlstate %', u.charge_id, SQLSTATE;
    END;
    UPDATE gateway_budget.unsettled x SET tried_at = clock_timestamp() WHERE x.charge_id = u.charge_id;
    IF v_status = 'ok' OR (v_status = 'not_found' AND u.cost <= u.est_cost AND u.tokens <= u.est_tokens) THEN
      UPDATE gateway_budget.unsettled x SET charge_due = false WHERE x.charge_id = u.charge_id;
    ELSIF v_status = 'not_found' THEN
      UPDATE gateway_budget.unsettled x SET hold_missing = true WHERE x.charge_id = u.charge_id;
    END IF;
  END LOOP;
  RETURN QUERY SELECT * FROM gateway_budget.unsettled x WHERE x.tenant_id = p_tenant AND (x.charge_due OR x.event_due)
    ORDER BY x.charge_id;
END $$;

-- The usage event of this charge was written (README, "Unsettled charges"). It never lifts a charge still due.
CREATE FUNCTION gateway_budget.event_written(p_region text, p_tenant text, p_charge_id text, OUT done boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  UPDATE gateway_budget.unsettled x SET event_due = false, event = NULL
    WHERE x.charge_id = p_charge_id AND x.tenant_id = p_tenant AND x.event_due;
  done := FOUND;
END $$;

-- Administrators only, after deciding a charge by hand (README): never granted to the gateway's role. Who decided and
-- why are required and kept with the row.
CREATE FUNCTION gateway_budget.write_off(p_charge_id text, p_by text, p_reason text, OUT done boolean) LANGUAGE plpgsql
SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  IF coalesce(btrim(p_by), '') = '' OR coalesce(btrim(p_reason), '') = '' THEN
    RAISE EXCEPTION 'write_off needs who decided and why';
  END IF;
  UPDATE gateway_budget.unsettled x SET charge_due = false, event_due = false, event = NULL,
      written_off_at = clock_timestamp(), written_off_by = p_by, written_off_reason = p_reason
    WHERE x.charge_id = p_charge_id AND (x.charge_due OR x.event_due);
  done := FOUND;
END $$;

-- As in 0002, except that the prune skips the records the trigger above keeps, so 1000 of them never stop it.
CREATE OR REPLACE FUNCTION gateway_budget.sweep(p_region text, p_retention interval) RETURNS SETOF text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE l record; v_now timestamptz; v_ids text[]; v_sent text[];
BEGIN
  PERFORM gateway_budget.check_region(p_region);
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
          ORDER BY y.expires_at LIMIT 1000 FOR UPDATE SKIP LOCKED) x;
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

-- The gateway's role may no longer call reserve itself: it reserves through this check of the tenant's latch, with the
-- same arguments and results. A reservation that passed the check just before a record is written can still be held,
-- as one that came a moment earlier would.
REVOKE ALL ON FUNCTION gateway_budget.reserve FROM PUBLIC, gateway_budget_runtime;
CREATE FUNCTION gateway_budget.reserve_unless_latched(p_region text, p_hold_id text, p_tenant text, p_kinds text[],
    p_ids text[], p_max_cost bigint[], p_max_tokens bigint[], p_cost bigint, p_tokens bigint, p_agent text,
    p_grant text, p_ttl interval, OUT status text, OUT hold_id text, OUT expires_at timestamptz, OUT scope text,
    OUT limit_kind text, OUT limit_value bigint, OUT current_value bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF EXISTS (SELECT FROM gateway_budget.unsettled u WHERE u.tenant_id = p_tenant AND (u.charge_due OR u.event_due)) THEN
    status := 'latched'; hold_id := p_hold_id;
    RETURN;
  END IF;
  SELECT r.status, r.hold_id, r.expires_at, r.scope, r.limit_kind, r.limit_value, r.current_value
    INTO status, hold_id, expires_at, scope, limit_kind, limit_value, current_value
    FROM gateway_budget.reserve(p_region, p_hold_id, p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens,
                                p_cost, p_tokens, p_agent, p_grant, p_ttl) r;
END $$;

REVOKE ALL ON FUNCTION gateway_budget.keep_due_hold, gateway_budget.write_off, gateway_budget.reserve_unless_latched,
  gateway_budget.record_unsettled, gateway_budget.settle_due, gateway_budget.event_written FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_budget.reserve_unless_latched, gateway_budget.record_unsettled,
  gateway_budget.settle_due, gateway_budget.event_written TO gateway_budget_runtime;
COMMIT;
