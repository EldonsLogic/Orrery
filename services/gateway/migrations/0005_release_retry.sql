-- PLT-011 slice C2, ADR-0138 decision 4: a release the gateway could not confirm is written down in `unsettled`
-- (`release_due`) with its original operation id and retried until its hold has ended, by any gateway process of the
-- region, also after the process that failed has stopped. A release that is due never refuses its tenant: until it
-- lands, the hold counts at its estimate (more than it should, never less). And finished rows are pruned by `sweep`.
-- Run after 0004 by an administrator, stopping at the first error (psql -v ON_ERROR_STOP=1). It refuses a database that
-- is not at version 4. Stop every gateway of the region first. Replaced from 0003: sweep (a new argument: how long a
-- finished row is kept) and reserve_unless_latched (it first retries the tenant's due releases).
BEGIN;
GRANT gateway_budget_owner TO CURRENT_USER;
SET LOCAL ROLE gateway_budget_owner;
DO $$ BEGIN
  IF to_regclass('gateway_budget.schema_version') IS NULL
     OR (SELECT v.version FROM gateway_budget.schema_version v) IS DISTINCT FROM 4 THEN
    RAISE EXCEPTION 'the budget store is not at version 4, so 0005 does not apply';
  END IF;
END $$;
UPDATE gateway_budget.schema_version SET version = 5;

-- A release row: charge_id is the release's operation id, hold_id its hold, every amount 0, charge_due and event_due
-- false. release_due until it has been tried against an ended hold or has landed; release_end says how it ended:
-- 'released' (it landed, now or before with its answer lost), 'too_late' (the hold was charged its estimate first:
-- nothing is given back), 'ended' (the hold ended otherwise: committed, released by another operation, or unsent and
-- past its TTL), 'missing' (no record of the hold). finished_at: when nothing was due any more (any row).
ALTER TABLE gateway_budget.unsettled
  ADD COLUMN release_due boolean NOT NULL DEFAULT false,
  ADD COLUMN release_end text CHECK (release_end IN ('released', 'too_late', 'ended', 'missing')),
  ADD COLUMN finished_at timestamptz,
  ADD CHECK (NOT (release_due AND release_end IS NOT NULL)),
  ADD CHECK (NOT (release_due OR release_end IS NOT NULL)
             OR (hold_id IS NOT NULL AND NOT charge_due AND NOT event_due AND cost = 0 AND tokens = 0));
CREATE INDEX unsettled_release_due ON gateway_budget.unsettled (tenant_id, hold_id) WHERE release_due;
CREATE INDEX unsettled_finished ON gateway_budget.unsettled (finished_at) WHERE finished_at IS NOT NULL;

-- Named to sort after owe_unsettled_event (BEFORE triggers run in name order), which may clear event_due on insert.
CREATE FUNCTION gateway_budget.stamp_finished() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  IF NEW.charge_due OR NEW.event_due OR NEW.release_due THEN
    NEW.finished_at := NULL;
  ELSIF TG_OP = 'INSERT' OR OLD.finished_at IS NULL THEN
    NEW.finished_at := clock_timestamp();
  ELSE
    NEW.finished_at := OLD.finished_at;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER stamp_finished BEFORE INSERT OR UPDATE ON gateway_budget.unsettled
  FOR EACH ROW EXECUTE FUNCTION gateway_budget.stamp_finished();
UPDATE gateway_budget.unsettled x SET finished_at = clock_timestamp() WHERE NOT (x.charge_due OR x.event_due);

-- Retries up to p_limit due releases (one tenant's, or with p_tenant NULL the region's), tried longest ago first, so
-- rows that keep failing never hold back the others. A row or a hold another transaction holds is skipped, never waited
-- for. Each release runs in its own subtransaction with its original operation id, so it lands once: a release that
-- landed before, with its answer lost, answers released again. Another tenant's hold is never released: record_release
-- refuses one, and the hold is looked up within the row's tenant only (another tenant's hold counts as 'missing').
-- Callers take at most 50 rows, under the 64 subtransactions a session keeps in its cache. Lock order as settle_due:
-- the row, then its hold; release_hold takes no layer lock. Internal: called by record_release, reserve_unless_latched
-- and sweep only.
CREATE FUNCTION gateway_budget.settle_releases(p_region text, p_tenant text, p_limit integer) RETURNS void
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
  END LOOP;
END $$;

-- Writes down a release the gateway could not confirm, then tries it once (and the tenant's other due ones). Never waits
-- for the hold's lock: that lock is why a release can fail while this record lands. Idempotent on the operation id; the
-- same id with another tenant or hold is an error, and so is a hold of another tenant, so no tenant's record can release
-- another's hold. due: still not tried against an ended hold (it is retried by the tenant's next reservation and by
-- sweep). A hold with no record is written down as finished ('missing').
CREATE FUNCTION gateway_budget.record_release(p_region text, p_op text, p_tenant text, p_hold_id text,
    OUT due boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE u gateway_budget.unsettled; v_owner text; v_found boolean;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF coalesce(p_op, '') = '' OR coalesce(p_tenant, '') = '' OR coalesce(p_hold_id, '') = '' THEN
    RAISE EXCEPTION 'bad hold release' USING ERRCODE = '22023';  -- content, never an outage (budget_postgres)
  END IF;
  SELECT x.tenant_id INTO v_owner FROM gateway_budget.hold x WHERE x.hold_id = p_hold_id;  -- no lock: never waits
  v_found := FOUND;
  IF v_found AND v_owner <> p_tenant THEN
    RAISE EXCEPTION 'the hold belongs to another tenant' USING ERRCODE = '22023';
  END IF;
  INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, est_tokens, late,
      charge_due, event_due, release_due, release_end)
    VALUES (p_op, p_tenant, p_hold_id, 0, 0, 0, 0, false, false, false, v_found,
            CASE WHEN NOT v_found THEN 'missing' END)
    ON CONFLICT DO NOTHING;
  IF NOT FOUND THEN
    SELECT * INTO STRICT u FROM gateway_budget.unsettled x WHERE x.charge_id = p_op;
    IF (u.tenant_id, u.hold_id) IS DISTINCT FROM (p_tenant, p_hold_id)
       OR NOT (u.release_due OR u.release_end IS NOT NULL) THEN
      RAISE EXCEPTION 'operation id already used' USING ERRCODE = '22023';
    END IF;
  END IF;
  PERFORM gateway_budget.settle_releases(p_region, p_tenant, 10);
  SELECT x.release_due INTO STRICT due FROM gateway_budget.unsettled x WHERE x.charge_id = p_op;
END $$;

-- As in 0003, except that the tenant's due releases are retried first (no layer lock; a failure there never refuses).
CREATE OR REPLACE FUNCTION gateway_budget.reserve_unless_latched(p_region text, p_hold_id text, p_tenant text,
    p_kinds text[], p_ids text[], p_max_cost bigint[], p_max_tokens bigint[], p_cost bigint, p_tokens bigint,
    p_agent text, p_grant text, p_ttl interval, OUT status text, OUT hold_id text, OUT expires_at timestamptz,
    OUT scope text, OUT limit_kind text, OUT limit_value bigint, OUT current_value bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF EXISTS (SELECT FROM gateway_budget.unsettled u WHERE u.tenant_id = p_tenant AND u.release_due) THEN
    PERFORM gateway_budget.settle_releases(p_region, p_tenant, 50);
  END IF;
  IF EXISTS (SELECT FROM gateway_budget.unsettled u WHERE u.tenant_id = p_tenant AND (u.charge_due OR u.event_due)) THEN
    status := 'latched'; hold_id := p_hold_id;
    RETURN;
  END IF;
  SELECT r.status, r.hold_id, r.expires_at, r.scope, r.limit_kind, r.limit_value, r.current_value
    INTO status, hold_id, expires_at, scope, limit_kind, limit_value, current_value
    FROM gateway_budget.reserve(p_region, p_hold_id, p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens,
                                p_cost, p_tokens, p_agent, p_grant, p_ttl) r;
END $$;

-- As in 0003, with two steps first and one change: due releases are retried (at most 50 per call), then finished
-- `unsettled` rows are pruned once they finished more than p_keep ago (at least 7 days): nothing due (no charge, event or
-- release), no owed event or alert left for the same id, never a row an administrator wrote off (the record of a
-- decision by hand) and never one whose usage event an operator wrote by hand (its trace; README). The change: a hold
-- whose release is written down and still due is never charged or ended here, whatever the number of due releases; it
-- keeps counting at its estimate until its release lands (the record shows the call never left; contract section 6.3
-- still says such a hold is charged and needs Eldon's wording, Q-1040). At most 1000 rows of each other step per call,
-- skipping rows another transaction holds.
DROP FUNCTION gateway_budget.sweep(text, interval);
CREATE FUNCTION gateway_budget.sweep(p_region text, p_retention interval, p_keep interval) RETURNS SETOF text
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

REVOKE ALL ON FUNCTION gateway_budget.stamp_finished, gateway_budget.settle_releases, gateway_budget.record_release,
  gateway_budget.sweep(text, interval, interval) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_budget.record_release, gateway_budget.sweep(text, interval, interval)
  TO gateway_budget_runtime;
COMMIT;
