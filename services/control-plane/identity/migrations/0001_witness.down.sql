-- Takes 0001_witness.sql back. Refused once it remembers a company: without it an old copy of that company goes unnoticed.
BEGIN;
LOCK TABLE agents_witness.seen IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
  IF EXISTS (SELECT FROM agents_witness.seen) THEN RAISE EXCEPTION 'the witness is in use: it is not removed'; END IF;
END $$;
DROP SCHEMA agents_witness CASCADE;
COMMIT;
