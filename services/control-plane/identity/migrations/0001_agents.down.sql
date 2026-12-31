-- Takes 0001_agents.sql back, as the owner of the database. Refused as soon as any company ever wrote: removing the store then
-- would forget who was stopped. The roles belong to the whole server and stay.
BEGIN;
DO $$ BEGIN
  PERFORM set_config('agents.tenant', '*', true);
  LOCK TABLE agents.company_head IN ACCESS EXCLUSIVE MODE;
  IF EXISTS (SELECT FROM agents.company_head) THEN RAISE EXCEPTION 'the store is in use: it is not removed'; END IF;
END $$;
DROP SCHEMA agents CASCADE;
COMMIT;
