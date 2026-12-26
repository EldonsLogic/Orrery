-- PLT-011 slice C1, ADR-0138 decision 4: a usage event or alert that is owed is kept in `owed`, written in the same
-- transaction as the charge that makes it owed, until a gateway process has delivered it and acknowledged it
-- (`ack_owed`). Any process may claim what is owed (`claim_owed`): a claim is a lease, and an acknowledgement is
-- fenced by the claim, so two processes never both clear one row, and one killed after its claim is replaced when its
-- lease ends. Delivery itself is at least once (README): an event keeps its event_id and an alert its hold id and kind.
-- An owed usage event stops nobody: it is stored with its cost and sent later (fix round 1 of #988, Eldon: option A).
-- A usage event recorded with an unsettled charge moves here (trigger below) and is sent automatically; one that could
-- not be built stays in `unsettled` and latches its tenant, as in 0003.
-- Run after 0003 by an administrator, stopping at the first error (psql -v ON_ERROR_STOP=1). It refuses a database that
-- is not at version 3. Stop every gateway of the region first. Replaced from 0003: write_off and event_written (a new
-- argument: the event id written).
BEGIN;
GRANT gateway_budget_owner TO CURRENT_USER;
SET LOCAL ROLE gateway_budget_owner;
DO $$ BEGIN
  IF to_regclass('gateway_budget.schema_version') IS NULL
     OR (SELECT v.version FROM gateway_budget.schema_version v) IS DISTINCT FROM 3 THEN
    RAISE EXCEPTION 'the budget store is not at version 3, so 0004 does not apply';
  END IF;
END $$;
UPDATE gateway_budget.schema_version SET version = 4;

-- owed_id is the hold id, or the charge id of a charge without a hold. No foreign key: the prune of a hold record must
-- never drop what is owed for it.
CREATE TABLE gateway_budget.owed (
  owed_id text NOT NULL CHECK (owed_id <> ''),
  kind text NOT NULL CHECK (kind IN ('event', 'overrun', 'platform_over_cap')),
  tenant_id text NOT NULL CHECK (tenant_id <> ''),
  event jsonb,  -- the meter.ai_usage event, sent unchanged (no prompt or output text)
  over_cost bigint, over_tokens bigint, late boolean,  -- the alert, as the commit returned it
  owed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  claim text,
  leased_until timestamptz,
  tries integer NOT NULL DEFAULT 0,
  PRIMARY KEY (owed_id, kind),
  CHECK (CASE WHEN kind = 'event' THEN event IS NOT NULL AND num_nonnulls(over_cost, over_tokens, late) = 0
              ELSE event IS NULL AND num_nulls(over_cost, over_tokens, late) = 0 END)
);
CREATE INDEX owed_free ON gateway_budget.owed (tenant_id, leased_until);

-- Every commit owes its alerts, by the rule of the commit's own answer (budget_postgres._outcome): `overrun` when it
-- overran or was late, `platform_over_cap` when it took the platform layer over its cap. A commit, a charge without a
-- hold, a replay by settle_due: each ends its hold here exactly once. Unclaimed: a live commit claims them below.
CREATE FUNCTION gateway_budget.owe_alerts() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, over_cost, over_tokens, late)
    SELECT NEW.hold_id, a.kind, NEW.tenant_id, NEW.over_cost, NEW.over_tokens, NEW.late
    FROM (VALUES ('overrun', NEW.over_cost > 0 OR NEW.over_tokens > 0 OR NEW.late),
                 ('platform_over_cap', NEW.platform_over_cap)) a (kind, due)
    WHERE a.due
    ON CONFLICT DO NOTHING;
  RETURN NULL;
END $$;
CREATE TRIGGER owe_alerts AFTER UPDATE OF state ON gateway_budget.hold
  FOR EACH ROW WHEN (NEW.state = 'committed' AND OLD.state <> 'committed') EXECUTE FUNCTION gateway_budget.owe_alerts();

-- A usage event recorded with an unsettled charge (a failed meter write) is owed here instead, as failed once: any
-- process may send it. If the commit already owes it, held by the call that failed,
-- that row is given up the same way. Only on the first record of a charge id: a repeat of a record whose event was
-- already delivered never owes it again. An event that could not be built (NULL), or is not this tenant's, stays in
-- `unsettled` and latches the tenant as before: a person decides.
CREATE FUNCTION gateway_budget.owe_unsettled_event() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  IF NEW.event_due AND jsonb_typeof(NEW.event) = 'object' AND NEW.event->>'tenant_id' = NEW.tenant_id THEN
    IF NOT EXISTS (SELECT FROM gateway_budget.unsettled u WHERE u.charge_id = NEW.charge_id) THEN
      INSERT INTO gateway_budget.owed AS o (owed_id, kind, tenant_id, event, tries)
        VALUES (coalesce(NEW.hold_id, NEW.charge_id), 'event', NEW.tenant_id, NEW.event, 1)
        ON CONFLICT (owed_id, kind) DO UPDATE SET claim = NULL, leased_until = clock_timestamp(),
          tries = greatest(o.tries, 1) WHERE o.tenant_id = NEW.tenant_id;
    END IF;
    NEW.event_due := false;
    NEW.event := NULL;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER owe_unsettled_event BEFORE INSERT ON gateway_budget.unsettled
  FOR EACH ROW EXECUTE FUNCTION gateway_budget.owe_unsettled_event();
-- A usage event already stored by version 3 moves here the same way, so it is sent with its own event_id.
INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, event, tries)
  SELECT coalesce(u.hold_id, u.charge_id), 'event', u.tenant_id, u.event, 1 FROM gateway_budget.unsettled u
  WHERE u.event_due AND jsonb_typeof(u.event) = 'object' AND u.event->>'tenant_id' = u.tenant_id ON CONFLICT DO NOTHING;
UPDATE gateway_budget.unsettled u SET event_due = false, event = NULL
  WHERE u.event_due AND jsonb_typeof(u.event) = 'object' AND u.event->>'tenant_id' = u.tenant_id;

CREATE FUNCTION gateway_budget.check_owing(p_tenant text, p_event jsonb, p_claim text, p_lease interval)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF (p_event IS NOT NULL AND (jsonb_typeof(p_event) <> 'object' OR p_event->>'tenant_id' IS DISTINCT FROM p_tenant))
     OR p_claim = '' OR p_lease IS NULL OR p_lease <= interval '0' OR p_lease > interval '1 hour' THEN
    RAISE EXCEPTION 'bad owed delivery' USING ERRCODE = '22023';
  END IF;
END $$;

-- What the commit that ended this hold owes: its event, plus the alerts the trigger wrote in this transaction, all
-- claimed by the committing process (p_claim) for p_lease, so no other process sends them while it does.
CREATE FUNCTION gateway_budget.owe_own(p_owed_id text, p_tenant text, p_event jsonb, p_claim text, p_lease interval)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, event)
    SELECT p_owed_id, 'event', p_tenant, p_event WHERE p_event IS NOT NULL ON CONFLICT DO NOTHING;
  UPDATE gateway_budget.owed o SET claim = p_claim, leased_until = clock_timestamp() + p_lease
    WHERE o.owed_id = p_owed_id AND o.tenant_id = p_tenant AND o.claim IS NULL AND o.tries = 0
      AND p_claim IS NOT NULL;  -- never an event a failed call gave up (a commit that lands after its record)
END $$;

CREATE FUNCTION gateway_budget.owed_backlog(p_tenant text) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT FROM gateway_budget.owed o WHERE o.tenant_id = p_tenant
                 AND (o.leased_until IS NULL OR o.leased_until <= clock_timestamp()))
$$;

-- commit_hold, plus what it owes, plus whether the tenant has owed rows nobody holds (backlog). A repeat of a commit
-- that landed gets its stored answer and owes nothing again. The hold row is locked first, as commit_hold does.
CREATE FUNCTION gateway_budget.commit_owing(p_region text, p_hold_id text, p_tenant text, p_op text, p_cost bigint,
    p_tokens bigint, p_event jsonb, p_claim text, p_lease interval, OUT status text, OUT hold_id text,
    OUT late boolean, OUT over_cost bigint, OUT over_tokens bigint, OUT platform_over_cap boolean, OUT backlog boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE v_repeat boolean;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  PERFORM gateway_budget.check_owing(p_tenant, p_event, p_claim, p_lease);
  SELECT x.state = 'committed' AND x.op_id = p_op INTO v_repeat FROM gateway_budget.hold x
    WHERE x.hold_id = p_hold_id AND x.tenant_id = p_tenant FOR UPDATE;
  SELECT c.* INTO status, hold_id, late, over_cost, over_tokens, platform_over_cap
    FROM gateway_budget.commit_hold(p_region, p_hold_id, p_tenant, p_op, p_cost, p_tokens) c;
  IF status = 'ok' AND NOT coalesce(v_repeat, false) THEN
    PERFORM gateway_budget.owe_own(p_hold_id, p_tenant, p_event, p_claim, p_lease);
  END IF;
  backlog := gateway_budget.owed_backlog(p_tenant);
END $$;

-- charge_unreserved, likewise. Its hold id is the operation id.
CREATE FUNCTION gateway_budget.charge_owing(p_region text, p_hold_id text, p_tenant text, p_kinds text[],
    p_ids text[], p_max_cost bigint[], p_max_tokens bigint[], p_cost bigint, p_tokens bigint, p_agent text,
    p_grant text, p_late boolean, p_event jsonb, p_claim text, p_lease interval, OUT status text, OUT hold_id text,
    OUT late boolean, OUT over_cost bigint, OUT over_tokens bigint, OUT platform_over_cap boolean, OUT backlog boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE v_repeat boolean;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  PERFORM gateway_budget.check_owing(p_tenant, p_event, p_claim, p_lease);
  SELECT x.state = 'committed' INTO v_repeat FROM gateway_budget.hold x
    WHERE x.hold_id = p_hold_id AND x.tenant_id = p_tenant FOR UPDATE;
  SELECT c.* INTO status, hold_id, late, over_cost, over_tokens, platform_over_cap
    FROM gateway_budget.charge_unreserved(p_region, p_hold_id, p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens,
                                          p_cost, p_tokens, p_agent, p_grant, p_late) c;
  IF status = 'ok' AND NOT coalesce(v_repeat, false) THEN
    PERFORM gateway_budget.owe_own(p_hold_id, p_tenant, p_event, p_claim, p_lease);
  END IF;
  backlog := gateway_budget.owed_backlog(p_tenant);
END $$;

-- Claims up to p_limit owed rows that nobody holds, for one tenant or (p_tenant NULL, the scheduled delivery of slice
-- D) the whole region; usage events only with p_events_only. Never tried first, then the longest since its last try,
-- so items that keep failing never hold back others. Rows another claimer holds are skipped, never waited for.
CREATE FUNCTION gateway_budget.claim_owed(p_region text, p_tenant text, p_claim text, p_lease interval,
    p_limit integer, p_events_only boolean) RETURNS SETOF gateway_budget.owed
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF coalesce(p_claim, '') = '' OR p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 1000 OR p_events_only IS NULL THEN
    RAISE EXCEPTION 'bad owed delivery' USING ERRCODE = '22023';
  END IF;
  PERFORM gateway_budget.check_owing(p_tenant, NULL, p_claim, p_lease);
  RETURN QUERY UPDATE gateway_budget.owed o
    SET claim = p_claim, leased_until = clock_timestamp() + p_lease, tries = o.tries + 1
    FROM (SELECT y.owed_id, y.kind FROM gateway_budget.owed y
          WHERE (p_tenant IS NULL OR y.tenant_id = p_tenant) AND (NOT p_events_only OR y.kind = 'event')
            AND (y.leased_until IS NULL OR y.leased_until <= clock_timestamp())
          ORDER BY y.leased_until NULLS FIRST, y.owed_at, y.owed_id, y.kind LIMIT p_limit FOR UPDATE SKIP LOCKED) z
    WHERE o.owed_id = z.owed_id AND o.kind = z.kind
    RETURNING o.*;
END $$;

-- Delivered: only rows of this tenant still held by this claim are cleared, so a claimer whose lease ended and was
-- taken over clears nothing.
CREATE FUNCTION gateway_budget.ack_owed(p_region text, p_tenant text, p_claim text, p_ids text[], p_kinds text[],
    OUT acked integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  DELETE FROM gateway_budget.owed o USING unnest(p_ids, p_kinds) a (id, kind)
    WHERE o.owed_id = a.id AND o.kind = a.kind AND o.tenant_id = p_tenant AND o.claim = p_claim;
  GET DIAGNOSTICS acked = ROW_COUNT;
END $$;

-- Not delivered: rows of this tenant still held by this claim are freed at once (never deleted), so the next call
-- may try again without waiting for the lease.
CREATE FUNCTION gateway_budget.release_owed(p_region text, p_tenant text, p_claim text, p_ids text[], p_kinds text[],
    OUT released integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  UPDATE gateway_budget.owed o SET claim = NULL, leased_until = clock_timestamp() FROM unnest(p_ids, p_kinds) a (id, kind)
    WHERE o.owed_id = a.id AND o.kind = a.kind AND o.tenant_id = p_tenant AND o.claim = p_claim;
  GET DIAGNOSTICS released = ROW_COUNT;
END $$;

CREATE FUNCTION gateway_budget.owed_of(p_region text, p_tenant text) RETURNS SETOF gateway_budget.owed
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  RETURN QUERY SELECT * FROM gateway_budget.owed o WHERE o.tenant_id = p_tenant ORDER BY o.owed_at, o.owed_id, o.kind;
END $$;

-- An operator who wrote by hand the event of a charge whose event could not be built leaves a trace: when, and the
-- event_id. A charge whose event is still due cannot be written off, so no owed event goes without one of the two.
ALTER TABLE gateway_budget.unsettled ADD COLUMN event_written_at timestamptz,
  ADD COLUMN event_written_id text CHECK (event_written_id <> '');
DROP FUNCTION gateway_budget.event_written(text, text, text);
CREATE FUNCTION gateway_budget.event_written(p_region text, p_tenant text, p_charge_id text, p_event_id text,
    OUT done boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  IF coalesce(p_event_id, '') = '' THEN
    RAISE EXCEPTION 'event_written needs the event id' USING ERRCODE = '22023';
  END IF;
  UPDATE gateway_budget.unsettled x SET event_due = false, event = NULL, event_written_at = clock_timestamp(),
      event_written_id = p_event_id
    WHERE x.charge_id = p_charge_id AND x.tenant_id = p_tenant AND x.event_due;
  done := FOUND;
END $$;
CREATE OR REPLACE FUNCTION gateway_budget.write_off(p_charge_id text, p_by text, p_reason text, OUT done boolean)
LANGUAGE plpgsql SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  IF coalesce(btrim(p_by), '') = '' OR coalesce(btrim(p_reason), '') = '' THEN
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

-- The gateway's role commits and charges only through the two functions above, so nothing it ends goes unowed.
REVOKE ALL ON FUNCTION gateway_budget.commit_hold, gateway_budget.charge_unreserved FROM PUBLIC, gateway_budget_runtime;
REVOKE ALL ON FUNCTION gateway_budget.owe_alerts, gateway_budget.owe_unsettled_event, gateway_budget.check_owing,
  gateway_budget.owe_own, gateway_budget.owed_backlog, gateway_budget.commit_owing,
  gateway_budget.charge_owing, gateway_budget.claim_owed, gateway_budget.ack_owed, gateway_budget.release_owed,
  gateway_budget.owed_of FROM PUBLIC;
REVOKE ALL ON FUNCTION gateway_budget.event_written FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_budget.event_written, gateway_budget.commit_owing, gateway_budget.charge_owing, gateway_budget.claim_owed,
  gateway_budget.ack_owed, gateway_budget.release_owed, gateway_budget.owed_of TO gateway_budget_runtime;
COMMIT;
