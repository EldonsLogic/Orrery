-- PLT-011 slice C1b, ADR-0138 decision 4: a sent hold that `sweep` charges its estimate after its TTL (a crash charge:
-- the gateway that sent the call stopped, or lost the reply) owes one alert, kind 'estimate_charged', written into
-- `owed` by the sweep in the same transaction as the charge, so no charge goes without its alert and a charge is made
-- once, so it owes once. Its amounts are the estimate charged, not an overrun; a late reply after it still owes its own
-- 'overrun' alert as before. Delivered like every owed alert (`claim_owed`, `ack_owed`): unclaimed, so any process
-- sends it. Holds charged before this migration owe nothing. The usage event of a crash charge is not built here.
-- Run after 0005 by an administrator, stopping at the first error (psql -v ON_ERROR_STOP=1). It refuses a database that
-- is not at version 5, and runs in one transaction, so a run that breaks leaves version 5 as it was and can be run
-- again. Stop every gateway of the region first. Replaced: owe_own from 0004 (it claims only the commit's own kinds)
-- and sweep from 0005 (same signature). The gateway's login gains no function.
BEGIN;
GRANT gateway_budget_owner TO CURRENT_USER;
SET LOCAL ROLE gateway_budget_owner;
DO $$ BEGIN
  IF to_regclass('gateway_budget.schema_version') IS NULL
     OR (SELECT v.version FROM gateway_budget.schema_version v) IS DISTINCT FROM 5 THEN
    RAISE EXCEPTION 'the budget store is not at version 5, so 0006 does not apply';
  END IF;
END $$;
UPDATE gateway_budget.schema_version SET version = 6;

ALTER TABLE gateway_budget.owed DROP CONSTRAINT owed_kind_check,
  ADD CONSTRAINT owed_kind_check CHECK (kind IN ('event', 'overrun', 'platform_over_cap', 'estimate_charged'));

-- The alert of every sent hold the sweep charges, in one statement. The sweep calls it after it has locked those holds
-- and before it takes any layer lock, so reservations never wait longer for a layer; the rows are new keys that only
-- the holder of the hold's lock writes, so it waits for nobody. Internal: called by sweep only.
CREATE FUNCTION gateway_budget.owe_estimate_charged(p_ids text[]) RETURNS void LANGUAGE plpgsql
SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, over_cost, over_tokens, late)
    SELECT h.hold_id, 'estimate_charged', h.tenant_id, h.cost, h.tokens, true FROM gateway_budget.hold h
    WHERE h.hold_id = ANY (p_ids)
    ON CONFLICT DO NOTHING;
END $$;

-- As in 0005, with one line added (marked 0006): the sent holds it charges owe their alert. Same signature, so its
-- grant stays and a gateway of version 5 calls it unchanged.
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

-- As in 0004, except that the committing process claims only what its commit owes (its event and its own alerts): a
-- crash charge's alert of the same hold stays free for any process, never held by a call that does not send it.
CREATE OR REPLACE FUNCTION gateway_budget.owe_own(p_owed_id text, p_tenant text, p_event jsonb, p_claim text,
    p_lease interval)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, event)
    SELECT p_owed_id, 'event', p_tenant, p_event WHERE p_event IS NOT NULL ON CONFLICT DO NOTHING;
  UPDATE gateway_budget.owed o SET claim = p_claim, leased_until = clock_timestamp() + p_lease
    WHERE o.owed_id = p_owed_id AND o.tenant_id = p_tenant AND o.claim IS NULL AND o.tries = 0
      AND o.kind IN ('event', 'overrun', 'platform_over_cap')
      AND p_claim IS NOT NULL;  -- never an event a failed call gave up (a commit that lands after its record)
END $$;

REVOKE ALL ON FUNCTION gateway_budget.owe_estimate_charged, gateway_budget.owe_own FROM PUBLIC;
COMMIT;
