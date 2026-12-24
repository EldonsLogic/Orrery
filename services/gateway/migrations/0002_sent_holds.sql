-- PLT-011, ADR-0138 decision 4, Q-923 (both founders 2026-12-20, option A): a hold whose call was sent to a provider is
-- charged its estimate when it expires; one never sent still ends free. Run after 0001 by an administrator, stopping
-- at the first error (psql -v ON_ERROR_STOP=1). It refuses a database that is not at version 1.
-- The gateway marks a hold sent before it calls the provider. The mark sets that hold's hold_layer rows to never
-- expire (the hold row keeps the real TTL), so a sent hold keeps counting at its estimate after its TTL with no
-- change to current_use, until a commit corrects it to the actual cost or sweep charges the estimate once. A late
-- commit of a sent hold adds actual minus whatever was already charged, so it never counts twice.
-- The seven existing functions keep their names, arguments and results, so their grants stay. An older gateway
-- refuses this database, because its login may run a function that gateway does not know: stop every gateway of the
-- region first.
BEGIN;
DO $$ BEGIN
  IF to_regnamespace('gateway_budget') IS NULL THEN
    RAISE EXCEPTION 'run 0001_budget_store.sql first';
  END IF;
  IF to_regclass('gateway_budget.schema_version') IS NOT NULL THEN  -- 0001 has no version table: it is version 1
    RAISE EXCEPTION 'the budget store is not at version 1, so 0002 does not apply';
  END IF;
END $$;
GRANT gateway_budget_owner TO CURRENT_USER;
SET LOCAL ROLE gateway_budget_owner;

-- One row: the schema version. Each later migration checks it first and sets its own.
CREATE TABLE gateway_budget.schema_version (
  one boolean PRIMARY KEY DEFAULT true CHECK (one),
  version integer NOT NULL
);
INSERT INTO gateway_budget.schema_version (version) VALUES (2);
-- When the call left. On an 'expired' hold it means the estimate was charged.
ALTER TABLE gateway_budget.hold ADD COLUMN sent_at timestamptz;

-- False: the hold may not be sent (ended, past its TTL and never marked, or another tenant's). A repeat of a mark that
-- landed answers true, even past the TTL, so a lost reply never strands a call. A first mark locks the hold row, then
-- its layers in the fixed order (as a commit does), and only then reads the clock: a reservation that judged the hold
-- expired has already committed, so the mark refuses; one that comes later waits and sees it sent (#915 L1).
CREATE FUNCTION gateway_budget.mark_sent(p_region text, p_hold_id text, p_tenant text, OUT marked boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE h gateway_budget.hold; l record; v_found boolean;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  SELECT * INTO h FROM gateway_budget.hold x WHERE x.hold_id = p_hold_id AND x.tenant_id = p_tenant FOR UPDATE;
  v_found := FOUND;  -- the PERFORMs below reset FOUND
  IF v_found AND h.state = 'open' AND h.sent_at IS NULL THEN
    FOR l IN SELECT * FROM gateway_budget.hold_layer x WHERE x.hold_id = p_hold_id
             ORDER BY gateway_budget.lock_rank(x.kind) LOOP
      PERFORM gateway_budget.lock_layer(l.kind, l.owner_id, l.layer_id);
    END LOOP;
  END IF;
  marked := v_found AND h.state = 'open' AND (h.sent_at IS NOT NULL OR h.expires_at > clock_timestamp());
  IF marked AND h.sent_at IS NULL THEN
    UPDATE gateway_budget.hold_layer y SET expires_at = 'infinity' WHERE y.hold_id = p_hold_id;
    UPDATE gateway_budget.hold x SET sent_at = clock_timestamp() WHERE x.hold_id = p_hold_id;
  END IF;
END $$;

-- As in 0001, except a hold already charged its estimate is corrected (v_add), and a late commit of a sent hold
-- overruns only by what exceeds the estimate: its room was never given back.
CREATE OR REPLACE FUNCTION gateway_budget.commit_hold(p_region text, p_hold_id text, p_tenant text, p_op text,
    p_cost bigint, p_tokens bigint, OUT status text, OUT hold_id text, OUT late boolean, OUT over_cost bigint,
    OUT over_tokens bigint, OUT platform_over_cap boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE
  l record; h gateway_budget.hold; v_now timestamptz; v_spent_cost bigint; v_spent_tokens bigint; v_over boolean;
  v_charged boolean; v_add_cost bigint; v_add_tokens bigint;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF p_cost IS NULL OR p_cost < 0 OR p_tokens IS NULL OR p_tokens < 0 THEN RAISE EXCEPTION 'bad amount'; END IF;
  hold_id := p_hold_id;
  SELECT * INTO h FROM gateway_budget.hold x WHERE x.hold_id = p_hold_id AND x.tenant_id = p_tenant FOR UPDATE;
  IF FOUND AND h.state = 'committed' AND h.op_id = p_op THEN
    IF h.spent_cost <> p_cost OR h.spent_tokens <> p_tokens THEN
      RAISE EXCEPTION 'operation id already used';
    END IF;
    status := 'ok'; late := h.late; over_cost := h.over_cost; over_tokens := h.over_tokens;
    platform_over_cap := h.platform_over_cap;
    RETURN;
  ELSIF NOT FOUND OR h.state NOT IN ('open', 'expired') THEN
    status := 'not_found';
    RETURN;
  END IF;
  FOR l IN SELECT * FROM gateway_budget.hold_layer x WHERE x.hold_id = p_hold_id
           ORDER BY gateway_budget.lock_rank(x.kind) LOOP
    PERFORM gateway_budget.lock_layer(l.kind, l.owner_id, l.layer_id);
  END LOOP;
  v_now := clock_timestamp();
  late := h.state = 'expired' OR h.expires_at <= v_now;
  v_charged := h.state = 'expired' AND h.sent_at IS NOT NULL;
  over_cost := CASE WHEN late AND h.sent_at IS NULL THEN p_cost ELSE greatest(0, p_cost - h.cost) END;
  over_tokens := CASE WHEN late AND h.sent_at IS NULL THEN p_tokens ELSE greatest(0, p_tokens - h.tokens) END;
  v_add_cost := p_cost - CASE WHEN v_charged THEN h.cost ELSE 0 END;
  v_add_tokens := p_tokens - CASE WHEN v_charged THEN h.tokens ELSE 0 END;
  v_over := over_cost > 0 OR over_tokens > 0;
  platform_over_cap := false;
  INSERT INTO gateway_budget.attribution AS a (tenant_id, dim, id, cost, tokens)
    SELECT p_tenant, 'agent', h.agent_id, v_add_cost, v_add_tokens WHERE h.agent_id IS NOT NULL
    ON CONFLICT (tenant_id, dim, id) DO UPDATE SET cost = a.cost + v_add_cost, tokens = a.tokens + v_add_tokens;
  INSERT INTO gateway_budget.attribution AS a (tenant_id, dim, id, cost, tokens)
    SELECT p_tenant, 'grant', h.grant_id, v_add_cost, v_add_tokens WHERE h.grant_id IS NOT NULL
    ON CONFLICT (tenant_id, dim, id) DO UPDATE SET cost = a.cost + v_add_cost, tokens = a.tokens + v_add_tokens;
  FOR l IN SELECT * FROM gateway_budget.hold_layer x WHERE x.hold_id = p_hold_id LOOP
    UPDATE gateway_budget.layer x
      SET spent_cost = x.spent_cost + v_add_cost, spent_tokens = x.spent_tokens + v_add_tokens,
          overrun_cost = x.overrun_cost + CASE WHEN l.kind = 'platform' THEN commit_hold.over_cost ELSE 0 END,
          overrun_tokens = x.overrun_tokens + CASE WHEN l.kind = 'platform' THEN commit_hold.over_tokens ELSE 0 END
      WHERE x.kind = l.kind AND x.owner_id = l.owner_id AND x.layer_id = l.layer_id
      RETURNING x.spent_cost, x.spent_tokens INTO STRICT v_spent_cost, v_spent_tokens;
    IF l.kind = 'platform' AND v_over THEN
      INSERT INTO gateway_budget.platform_overrun AS o VALUES (p_tenant, over_cost, over_tokens)
        ON CONFLICT (tenant_id) DO UPDATE
        SET cost = o.cost + excluded.cost, tokens = o.tokens + excluded.tokens;
      platform_over_cap :=
        (coalesce(v_spent_cost > l.max_cost, false) OR coalesce(v_spent_tokens > l.max_tokens, false))
        AND NOT (coalesce(v_spent_cost - v_add_cost > l.max_cost, false)
                 OR coalesce(v_spent_tokens - v_add_tokens > l.max_tokens, false));
    END IF;
  END LOOP;
  DELETE FROM gateway_budget.hold_layer x WHERE x.hold_id = p_hold_id;
  UPDATE gateway_budget.hold x
    SET state = 'committed', ended_at = v_now, op_id = p_op, spent_cost = p_cost, spent_tokens = p_tokens,
        late = commit_hold.late,
        over_cost = commit_hold.over_cost, over_tokens = commit_hold.over_tokens,
        platform_over_cap = commit_hold.platform_over_cap
    WHERE x.hold_id = p_hold_id;
  status := 'ok';
END $$;

-- Housekeeping: caps never depend on it. Prunes ended holds after the retention, then ends open holds past their TTL,
-- at most 1000 of each per call: an unsent one free, a sent one charged its estimate once. The hold rows are locked
-- first (skipping any a commit holds), then the layers of the sent ones in one global order, so it cannot deadlock
-- with a reservation or a commit.
CREATE OR REPLACE FUNCTION gateway_budget.sweep(p_region text, p_retention interval) RETURNS SETOF text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE l record; v_now timestamptz; v_ids text[]; v_sent text[];
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  DELETE FROM gateway_budget.hold d WHERE d.hold_id IN (
    SELECT x.hold_id FROM gateway_budget.hold x
    WHERE x.state <> 'open' AND x.ended_at < clock_timestamp() - greatest(p_retention, interval '5 minutes')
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

-- As in 0001, except a sent hold past its TTL still counts as held until it is charged or committed.
CREATE OR REPLACE FUNCTION gateway_budget.attribution_of(p_region text, p_tenant text)
RETURNS TABLE (dim text, id text, cost bigint, tokens bigint, held_cost bigint, held_tokens bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  RETURN QUERY
    SELECT coalesce(a.dim, h.dim), coalesce(a.id, h.id), a.cost, a.tokens, coalesce(h.cost, 0), coalesce(h.tokens, 0)
    FROM (SELECT * FROM gateway_budget.attribution x WHERE x.tenant_id = p_tenant) a
    FULL JOIN (SELECT d.dim, d.id, sum(x.cost)::bigint AS cost, sum(x.tokens)::bigint AS tokens
               FROM gateway_budget.hold x
               CROSS JOIN LATERAL (VALUES ('agent', x.agent_id), ('grant', x.grant_id)) AS d (dim, id)
               WHERE x.tenant_id = p_tenant AND x.state = 'open'
                 AND (x.expires_at > clock_timestamp() OR x.sent_at IS NOT NULL) AND d.id IS NOT NULL
               GROUP BY d.dim, d.id) h ON a.dim = h.dim AND a.id = h.id;
END $$;

-- 0001's default privileges already take EXECUTE on the new function away from PUBLIC; checked here all the same.
REVOKE ALL ON FUNCTION gateway_budget.mark_sent FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_budget.mark_sent TO gateway_budget_runtime;
COMMIT;
