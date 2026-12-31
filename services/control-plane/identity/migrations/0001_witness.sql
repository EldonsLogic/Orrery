-- PLT-056, ADR-0120 item 7: the witness of the agent stores. It remembers how many writes each company of each region had made,
-- so that a restored old copy of a store is noticed. Run it as the owner of a database on ANOTHER server than the store,
-- with backups of its own. Then make identity's login, IN ROLE agents_witness_writer, and GRANT it CONNECT.
BEGIN;
DO $$ DECLARE r text; BEGIN
  FOREACH r IN ARRAY ARRAY['agents_witness_owner', 'agents_witness_writer'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r) THEN EXECUTE format('CREATE ROLE %I NOLOGIN', r); END IF;
  END LOOP;
  EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', current_database());
  IF has_database_privilege('public', current_database(), 'CONNECT') THEN
    RAISE EXCEPTION 'run this as the owner of the database';
  END IF;
END $$;
GRANT agents_witness_owner TO CURRENT_USER;
CREATE SCHEMA agents_witness AUTHORIZATION agents_witness_owner;
SET LOCAL ROLE agents_witness_owner;
CREATE TABLE agents_witness.seen (
  region text COLLATE "C" NOT NULL,
  tenant_id text COLLATE "C" NOT NULL,
  n bigint NOT NULL CHECK (n > 0),
  PRIMARY KEY (region, tenant_id)
);
CREATE FUNCTION agents_witness.read(p_region text, p_tenant text) RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT coalesce((SELECT s.n FROM agents_witness.seen s WHERE s.region = p_region AND s.tenant_id = p_tenant), 0);
$$;
-- Only ever upwards.
CREATE FUNCTION agents_witness.raise_to(p_region text, p_tenant text, p_n bigint) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  INSERT INTO agents_witness.seen AS s VALUES (p_region, p_tenant, p_n)
    ON CONFLICT (region, tenant_id) DO UPDATE SET n = excluded.n WHERE excluded.n > s.n;
$$;
CREATE FUNCTION agents_witness.companies(p_region text) RETURNS TABLE (tenant_id text, n bigint)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT s.tenant_id, s.n FROM agents_witness.seen s WHERE s.region = p_region;
$$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA agents_witness FROM PUBLIC;
GRANT USAGE ON SCHEMA agents_witness TO agents_witness_writer;
GRANT EXECUTE ON FUNCTION agents_witness.read, agents_witness.raise_to, agents_witness.companies TO agents_witness_writer;
COMMIT;
