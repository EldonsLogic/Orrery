-- PLT-011 slice D, ADR-0138 decision 4: one read for the budget housekeeper's alarm. It says how old the oldest owed
-- event or alert is (held by a claim or not) and how old the oldest written-down release still due is, with their ids
-- and how many there are: ids, kinds, ages and counts only, never an amount or an event body. An owed item ages from
-- `owed_at` and a due release from `recorded_at`, never from a try, so an item retried on every run still grows old.
-- Run after 0006 by an administrator, stopping at the first error (psql -v ON_ERROR_STOP=1). It refuses a database that
-- is not at version 6, and runs in one transaction, so a run that breaks leaves version 6 as it was and can be run
-- again. Stop every gateway of the region first. The gateway's login gains this one read; nothing else changes.
BEGIN;
GRANT gateway_budget_owner TO CURRENT_USER;
SET LOCAL ROLE gateway_budget_owner;
DO $$ BEGIN
  IF to_regclass('gateway_budget.schema_version') IS NULL
     OR (SELECT v.version FROM gateway_budget.schema_version v) IS DISTINCT FROM 6 THEN
    RAISE EXCEPTION 'the budget store is not at version 6, so 0007 does not apply';
  END IF;
END $$;
UPDATE gateway_budget.schema_version SET version = 7;

CREATE INDEX owed_age ON gateway_budget.owed (owed_at);
CREATE INDEX unsettled_release_age ON gateway_budget.unsettled (recorded_at) WHERE release_due;

-- Ages in seconds by the database's clock; NULL fields when nothing is owed or due. Takes no lock and changes nothing.
CREATE FUNCTION gateway_budget.backlog_age(p_region text, OUT owed bigint, OUT owed_age_s double precision,
    OUT owed_id text, OUT owed_kind text, OUT owed_tenant text, OUT releases_due bigint,
    OUT release_age_s double precision, OUT release_op text, OUT release_hold text, OUT release_tenant text)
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
END $$;

REVOKE ALL ON FUNCTION gateway_budget.backlog_age FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_budget.backlog_age TO gateway_budget_runtime;
COMMIT;
