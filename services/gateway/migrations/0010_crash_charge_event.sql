-- PLT-011, ADR-0138 decision 4, contract 4 0.13.0 (events.md section 3, "Which AI usage counts"): a sent hold that
-- `sweep` charges its estimate after its TTL (a crash charge) owes one `meter.ai_usage` event, beside its alert of 0006.
-- The gateway marks a hold sent through `mark_sent_owing`, which keeps with the hold the usage event such a charge owes:
-- the hold's estimate, marked `estimate: true`, naming the hold (`hold_id`), with the hold's cost, the input bound and
-- output limit as its tokens (together the hold's tokens) and no cached tokens. The function refuses any other event,
-- and a mark without one. The sweep that charges the hold writes that event into `owed` in the same transaction as the
-- charge and its alert, with `occurred_at` and `recorded_at` set to the time of the charge, under its own `event_id`
-- (not the hold id), so the event of a reply that still comes later is owed beside it and never in its place. A hold is
-- charged once, so it owes once. The kept event goes with the hold's row: it is deleted when the sweep prunes the row.
-- A hold marked sent before this migration keeps no event: its crash charge owes the alert only (README).
-- Run after 0009 by an administrator, stopping at the first error (psql -v ON_ERROR_STOP=1). It refuses a database that
-- is not at version 9, and runs in one transaction, so a run that breaks leaves version 9 as it was and can be run
-- again. Stop every gateway of the region first. The gateway's login gains `mark_sent_owing` and loses `mark_sent`, so
-- a gateway of version 9 refuses this database (its login may run a function it does not know), and one of its pooled
-- connections fails at its mark, before the provider is called. Replaced: owe_estimate_charged from 0006 (same
-- signature, called only by the sweep, which stays as 0009 left it).
BEGIN;
GRANT gateway_budget_owner TO CURRENT_USER;
SET LOCAL ROLE gateway_budget_owner;
DO $$ BEGIN
  IF to_regclass('gateway_budget.schema_version') IS NULL
     OR (SELECT v.version FROM gateway_budget.schema_version v) IS DISTINCT FROM 9 THEN
    RAISE EXCEPTION 'the budget store is not at version 9, so 0010 does not apply';
  END IF;
END $$;
UPDATE gateway_budget.schema_version SET version = 10;

-- The usage event a crash charge of this hold owes, kept from its mark until the row is pruned (ids, counts and codes).
ALTER TABLE gateway_budget.hold ADD COLUMN estimate_event jsonb;

-- mark_sent of 0002 with the event kept: checked first, then the mark, then kept in the same statement. A repeat of a
-- mark that landed answers true and keeps the first event.
CREATE FUNCTION gateway_budget.mark_sent_owing(p_region text, p_hold_id text, p_tenant text, p_event jsonb,
    OUT marked boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE h gateway_budget.hold; d jsonb := p_event -> 'data';
BEGIN
  IF p_event IS NULL THEN
    RAISE EXCEPTION 'a sent hold keeps the usage event of its charge' USING ERRCODE = '22004';
  END IF;
  SELECT m.marked INTO marked FROM gateway_budget.mark_sent(p_region, p_hold_id, p_tenant) m;
  IF NOT marked THEN
    RETURN;
  END IF;
  SELECT * INTO h FROM gateway_budget.hold x WHERE x.hold_id = p_hold_id AND x.tenant_id = p_tenant;  -- locked above
  IF jsonb_typeof(p_event) IS DISTINCT FROM 'object' OR jsonb_typeof(d) IS DISTINCT FROM 'object'
     OR p_event ->> 'tenant_id' IS DISTINCT FROM p_tenant OR p_event ->> 'type' IS DISTINCT FROM 'meter.ai_usage'
     OR jsonb_typeof(p_event -> 'event_id') IS DISTINCT FROM 'string' OR p_event ->> 'event_id' = ''
     OR d ->> 'hold_id' IS DISTINCT FROM p_hold_id OR d -> 'estimate' IS DISTINCT FROM 'true'::jsonb
     OR jsonb_typeof(d -> 'input_tokens') IS DISTINCT FROM 'number'
     OR jsonb_typeof(d -> 'output_tokens') IS DISTINCT FROM 'number'
     OR d -> 'cost_micro_usd' IS DISTINCT FROM to_jsonb(h.cost) OR d -> 'cached_tokens' IS DISTINCT FROM '0'::jsonb
     OR (d ->> 'input_tokens')::numeric + (d ->> 'output_tokens')::numeric IS DISTINCT FROM h.tokens
     OR (d ->> 'input_tokens')::numeric < 0 OR (d ->> 'output_tokens')::numeric < 0 THEN
    RAISE EXCEPTION 'the kept event must be this hold''s own estimate' USING ERRCODE = '22023';
  END IF;
  UPDATE gateway_budget.hold x SET estimate_event = p_event WHERE x.hold_id = p_hold_id AND x.estimate_event IS NULL;
END $$;

-- As in 0006, plus (marked 0010): each charged hold that kept an event owes it, stamped with the time of the charge and
-- keyed by its own event id. Internal: called by sweep only, after it has locked those holds.
CREATE OR REPLACE FUNCTION gateway_budget.owe_estimate_charged(p_ids text[]) RETURNS void LANGUAGE plpgsql
SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE v_at text := to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"');
BEGIN
  INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, over_cost, over_tokens, late)
    SELECT h.hold_id, 'estimate_charged', h.tenant_id, h.cost, h.tokens, true FROM gateway_budget.hold h
    WHERE h.hold_id = ANY (p_ids)
    ON CONFLICT DO NOTHING;
  INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, event)  -- 0010
    SELECT h.estimate_event ->> 'event_id', 'event', h.tenant_id,
           h.estimate_event || jsonb_build_object('occurred_at', v_at, 'recorded_at', v_at)
    FROM gateway_budget.hold h WHERE h.hold_id = ANY (p_ids) AND h.estimate_event IS NOT NULL
    ON CONFLICT DO NOTHING;
END $$;

-- The rights, stated again exactly: the gateway's login marks through mark_sent_owing only; PUBLIC runs neither.
REVOKE ALL ON FUNCTION gateway_budget.mark_sent, gateway_budget.mark_sent_owing, gateway_budget.owe_estimate_charged
  FROM PUBLIC;
REVOKE ALL ON FUNCTION gateway_budget.mark_sent, gateway_budget.owe_estimate_charged FROM gateway_budget_runtime;
GRANT EXECUTE ON FUNCTION gateway_budget.mark_sent_owing TO gateway_budget_runtime;
COMMIT;
