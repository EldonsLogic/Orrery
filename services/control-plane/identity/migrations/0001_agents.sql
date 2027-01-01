-- PLT-056, ADR-0120 item 7: agent grants, the schedules their owners confirmed, and agent runs, of one country region.
-- Run once per region database by an administrator who owns the database, stopping at the first error
-- (psql -v ON_ERROR_STOP=1). Then INSERT INTO agents.store (region) VALUES ('<region>'), make one login for each service
-- account, IN ROLE agents_runtime, agents_control or agents_identity (one of them only), GRANT it CONNECT, and name the
-- account of each runtime login in agents.runtime_login. Identity holds all of these logins; the runtime has none.
-- No login has a right on any table: it may only execute the functions of its role, each for one company, and row-level
-- security hides every other company's rows from the function too. Only stale_companies and heads read across companies.
-- Every write goes through begin_write: it takes the company's turn, refuses an old copy (the company's number is behind
-- the witness, `p_seen`) and counts. A function that refuses raises, which undoes all of it. Times are this database's clock.
BEGIN;
DO $$ DECLARE r text; BEGIN
  FOREACH r IN ARRAY ARRAY['agents_owner', 'agents_runtime', 'agents_control', 'agents_identity'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r) THEN EXECUTE format('CREATE ROLE %I NOLOGIN', r); END IF;
  END LOOP;
  EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', current_database());
  IF has_database_privilege('public', current_database(), 'CONNECT') THEN  -- only a warning if not the database owner
    RAISE EXCEPTION 'run this as the owner of the database';
  END IF;
END $$;
GRANT agents_owner TO CURRENT_USER;
CREATE SCHEMA agents AUTHORIZATION agents_owner;
SET LOCAL ROLE agents_owner;

CREATE TABLE agents.store (
  one boolean PRIMARY KEY DEFAULT true CHECK (one),
  region text NOT NULL CHECK (region <> ''),
  version integer NOT NULL DEFAULT 1
);
CREATE TABLE agents.runtime_login (login name PRIMARY KEY, runtime_id text NOT NULL UNIQUE CHECK (runtime_id <> ''));
-- How many writes each company has made. The witness, in another place, remembers the same number.
CREATE TABLE agents.company_head (
  tenant_id text COLLATE "C" PRIMARY KEY,
  n bigint NOT NULL CHECK (n >= 0),
  reopened_at bigint NOT NULL DEFAULT -1  -- what was due until then may have run in the time that a restore lost
);
CREATE TABLE agents.agent_grant (
  tenant_id text COLLATE "C" NOT NULL,
  grant_id text COLLATE "C" NOT NULL CHECK (grant_id <> ''),
  agent_id text COLLATE "C" NOT NULL CHECK (agent_id <> ''),
  owner_id text COLLATE "C" NOT NULL CHECK (owner_id <> ''),
  version bigint NOT NULL CHECK (version > 0),
  state text NOT NULL CHECK (state IN ('active', 'paused', 'suspended', 'expired', 'revoked', 'killed')),
  max_data_class text NOT NULL CHECK (max_data_class IN ('C0', 'C1', 'C2', 'C3')),
  expires_at bigint NOT NULL,
  terms text NOT NULL CHECK (jsonb_typeof(terms::jsonb) = 'object'),  -- role, tools, scope, caps: for OPR-007 and OPR-004
  stopped bigint,  -- the company's number of the write that last stopped it
  PRIMARY KEY (tenant_id, grant_id)
);
CREATE UNIQUE INDEX one_grant ON agents.agent_grant (tenant_id, agent_id) WHERE state <> 'revoked';
-- An agent that needs a named release before any grant of it is active again, a new one too. It outlives the grant: a kill
-- belongs to the agent (agent-least-privilege section 12). `restored`: a kill may be among the writes that a restore lost.
CREATE TABLE agents.agent_hold (
  tenant_id text COLLATE "C" NOT NULL,
  agent_id text COLLATE "C" NOT NULL,
  why text NOT NULL CHECK (why IN ('killed', 'restored')),
  n bigint NOT NULL,  -- the company's number of the write that stopped it: a release names the stop it lifts
  PRIMARY KEY (tenant_id, agent_id)
);
-- What the owner confirmed to identity with their own session. Another version of anything in it is another confirmation.
CREATE TABLE agents.confirmed_schedule (
  tenant_id text COLLATE "C" NOT NULL,
  schedule_id text COLLATE "C" NOT NULL CHECK (schedule_id <> ''),
  version bigint NOT NULL CHECK (version > 0),
  owner_id text COLLATE "C" NOT NULL,
  agent_id text COLLATE "C" NOT NULL,
  grant_id text COLLATE "C" NOT NULL,
  grant_version bigint NOT NULL,
  start_at bigint NOT NULL CHECK (start_at >= 0),
  cadence_s bigint NOT NULL CHECK (cadence_s > 0),
  window_s bigint NOT NULL CHECK (window_s > 0 AND window_s <= cadence_s),  -- a slot may start this long after it is due
  session_version bigint NOT NULL CHECK (session_version > 0),  -- the owner's at that moment: it ends with their sessions
  active boolean NOT NULL DEFAULT true,
  held bigint,  -- the company's number of the write by which another than its owner stopped it: a release names it
  PRIMARY KEY (tenant_id, schedule_id),
  FOREIGN KEY (tenant_id, grant_id) REFERENCES agents.agent_grant
);
CREATE TABLE agents.agent_run (
  tenant_id text COLLATE "C" NOT NULL,
  run_id text COLLATE "C" NOT NULL CHECK (run_id <> ''),
  runtime_id text NOT NULL,
  agent_id text COLLATE "C" NOT NULL,
  grant_id text COLLATE "C" NOT NULL,
  grant_version bigint NOT NULL,
  on_behalf_of text COLLATE "C" NOT NULL,
  obo_session_version bigint NOT NULL CHECK (obo_session_version > 0),
  thread_id text COLLATE "C",
  started_at bigint NOT NULL,
  status text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'finished', 'cancelled')),
  version bigint NOT NULL DEFAULT 1,
  session_id text COLLATE "C",   -- of a chat run. No function writes one yet: identity has no source for its thread
  schedule_id text COLLATE "C",
  due_at bigint,  -- the moment of the schedule that this run is for: start_at + slot * cadence_s
  end_reason text,
  PRIMARY KEY (tenant_id, run_id),
  FOREIGN KEY (tenant_id, grant_id) REFERENCES agents.agent_grant,
  CHECK (num_nonnulls(session_id, schedule_id) = 1),
  CHECK ((schedule_id IS NULL) = (due_at IS NULL)),
  CHECK (schedule_id IS NULL OR thread_id IS NULL)  -- a scheduled run has no chat (Q-937)
);
CREATE UNIQUE INDEX one_open_run ON agents.agent_run (tenant_id, schedule_id) WHERE status = 'running';
CREATE UNIQUE INDEX one_run_a_moment ON agents.agent_run (tenant_id, schedule_id, due_at);
CREATE INDEX open_runs ON agents.agent_run (started_at) WHERE status = 'running';

DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['company_head', 'agent_hold', 'agent_grant', 'confirmed_schedule', 'agent_run'] LOOP
    EXECUTE format('ALTER TABLE agents.%I ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY one_company ON agents.%I USING (tenant_id = current_setting('agents.tenant', true)
      OR current_setting('agents.tenant', true) = '*')$p$, t);
  END LOOP;
END $$;

-- The second wall behind the functions: no version comes back, a revoked grant and an ended run stay so, nothing goes.
CREATE FUNCTION agents.keep_grant() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'a grant is never removed'; END IF;
  IF NEW.version <= OLD.version OR (OLD.state = 'revoked' AND NEW.state <> 'revoked')
     OR (NEW.tenant_id, NEW.grant_id, NEW.agent_id, NEW.owner_id) IS DISTINCT FROM
        (OLD.tenant_id, OLD.grant_id, OLD.agent_id, OLD.owner_id) THEN
    RAISE EXCEPTION 'this change of a grant is not possible';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER keep_grant BEFORE UPDATE OR DELETE ON agents.agent_grant FOR EACH ROW EXECUTE FUNCTION agents.keep_grant();
CREATE FUNCTION agents.keep_run() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'a run is never removed'; END IF;
  IF OLD.status <> 'running' OR NEW.version <= OLD.version
     OR to_jsonb(NEW) - ARRAY['status', 'version', 'end_reason'] <> to_jsonb(OLD) - ARRAY['status', 'version', 'end_reason'] THEN
    RAISE EXCEPTION 'a run only raises its version, or ends once';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER keep_run BEFORE UPDATE OR DELETE ON agents.agent_run FOR EACH ROW EXECUTE FUNCTION agents.keep_run();

CREATE FUNCTION agents.now_s() RETURNS bigint LANGUAGE sql AS $$ SELECT floor(extract(epoch FROM clock_timestamp()))::bigint $$;

-- SQLSTATE AG001: an old copy. AG077: about the grant. AG079: about the run. The message is a closed word, for the audit.
CREATE FUNCTION agents.enter(p_tenant text, p_seen bigint) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF p_tenant IS NULL OR p_tenant !~ '^[A-Za-z0-9_.:-]{1,128}$' THEN RAISE EXCEPTION 'bad company id'; END IF;
  PERFORM set_config('agents.tenant', p_tenant, true);  -- until the end of this transaction
  IF p_seen IS NULL OR coalesce((SELECT h.n FROM agents.company_head h WHERE h.tenant_id = p_tenant), 0) < p_seen THEN
    RAISE EXCEPTION USING ERRCODE = 'AG001', MESSAGE = 'store_rolled_back';
  END IF;
END $$;
CREATE FUNCTION agents.begin_write(p_tenant text, p_seen bigint) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE head bigint;
BEGIN
  PERFORM agents.enter(p_tenant, p_seen);
  INSERT INTO agents.company_head AS h (tenant_id, n) VALUES (p_tenant, 1) ON CONFLICT (tenant_id) DO UPDATE SET n = h.n + 1
    RETURNING h.n INTO head;  -- holds the company's turn until the end of this transaction
  RETURN head;
END $$;
CREATE FUNCTION agents.end_open_runs(p_tenant text, p_grant text, p_schedule text, p_why text) RETURNS void LANGUAGE sql AS $$
  UPDATE agents.agent_run r SET status = 'cancelled', version = r.version + 1, end_reason = p_why
    WHERE r.tenant_id = p_tenant AND r.status = 'running' AND (r.grant_id = p_grant OR r.schedule_id = p_schedule);
$$;

-- What a release of this agent has to know: the last stop and its number. That is the hold whenever there is one, because a
-- release ends it, and because a suspension of a held agent moves the number of the hold (stop_grant).
CREATE FUNCTION agents.stop_now(p_tenant text, p_agent text) RETURNS TABLE (why text, n bigint) LANGUAGE sql AS $$
  SELECT x.why, x.n FROM (
    SELECT 'agent_' || h.why, h.n FROM agents.agent_hold h WHERE h.tenant_id = p_tenant AND h.agent_id = p_agent
    UNION ALL
    SELECT 'grant_stopped', g.stopped FROM agents.agent_grant g WHERE g.tenant_id = p_tenant AND g.agent_id = p_agent
      AND g.state = 'suspended'
  ) x (why, n) ORDER BY x.why = 'grant_stopped' LIMIT 1;
$$;

CREATE FUNCTION agents.region() RETURNS text LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT s.region FROM agents.store s WHERE s.version = 1;
$$;

-- Reads --------------------------------------------------------------------------------------------------------------
-- `active` is off from the second the grant expires, whatever its state says.
CREATE FUNCTION agents.grant_of(p_tenant text, p_seen bigint, p_grant text, p_agent text)
RETURNS TABLE (tenant_id text, agent_id text, grant_id text, version bigint, active boolean, max_data_class text,
               owner_id text, expires_at bigint, terms text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM agents.enter(p_tenant, p_seen);
  RETURN QUERY SELECT g.tenant_id, g.agent_id, g.grant_id, g.version, g.state = 'active' AND agents.now_s() < g.expires_at,
      g.max_data_class, g.owner_id, g.expires_at, g.terms
    FROM agents.agent_grant g WHERE g.tenant_id = p_tenant
      AND CASE WHEN p_grant IS NOT NULL THEN g.grant_id = p_grant ELSE g.agent_id = p_agent AND g.state <> 'revoked' END;
END $$;
CREATE FUNCTION agents.stop_of(p_tenant text, p_seen bigint, p_agent text) RETURNS TABLE (why text, number bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM agents.enter(p_tenant, p_seen);
  RETURN QUERY SELECT s.why, s.n FROM agents.stop_now(p_tenant, p_agent) s;
END $$;
CREATE FUNCTION agents.schedule_of(p_tenant text, p_seen bigint, p_schedule text) RETURNS SETOF agents.confirmed_schedule
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM agents.enter(p_tenant, p_seen);
  RETURN QUERY SELECT s.* FROM agents.confirmed_schedule s WHERE s.tenant_id = p_tenant AND s.schedule_id = p_schedule;
END $$;
CREATE FUNCTION agents.run_of(p_tenant text, p_seen bigint, p_run text) RETURNS SETOF agents.agent_run
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM agents.enter(p_tenant, p_seen);
  RETURN QUERY SELECT r.* FROM agents.agent_run r WHERE r.tenant_id = p_tenant AND r.run_id = p_run;
END $$;
-- Every company this copy knows, to compare with the witness: a company that is missing here is an old copy too.
CREATE FUNCTION agents.heads() RETURNS TABLE (tenant_id text, n bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM set_config('agents.tenant', '*', true);
  RETURN QUERY SELECT h.tenant_id, h.n FROM agents.company_head h;
END $$;

-- Grants and schedules -----------------------------------------------------------------------------------------------
-- Version 1 is a new grant, any other follows exactly the one before it. A suspended grant comes back only as a release, and
-- a killed agent gets no grant at all without one, whatever became of the grant it had (agent-least-privilege sections 12
-- and 15). `p_release` is the number of the stop that the releaser saw: after a later stop it lifts nothing. The release
-- ends the hold. Every write gives the company's new number.
CREATE FUNCTION agents.put_grant(p_tenant text, p_seen bigint, p_grant text, p_agent text, p_owner text, p_version bigint,
    p_class text, p_expires bigint, p_terms text, p_release bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE head bigint; done bigint; held text; stopped bigint;
BEGIN
  head := agents.begin_write(p_tenant, p_seen);
  IF (p_expires > agents.now_s()) IS NOT TRUE THEN RAISE EXCEPTION USING ERRCODE = 'AG077', MESSAGE = 'grant_expired'; END IF;
  SELECT s.why, s.n INTO held, stopped FROM agents.stop_now(p_tenant, p_agent) s;
  IF p_release IS NULL AND held IS NOT NULL THEN
    RAISE EXCEPTION USING ERRCODE = 'AG077', MESSAGE = held;
  END IF;
  IF p_release IS NOT NULL AND p_release IS DISTINCT FROM stopped THEN
    RAISE EXCEPTION USING ERRCODE = 'AG077', MESSAGE = 'release_stale';
  END IF;
  DELETE FROM agents.agent_hold h WHERE h.tenant_id = p_tenant AND h.agent_id = p_agent;  -- undone if this is refused
  IF p_version = 1 THEN
    INSERT INTO agents.agent_grant VALUES (p_tenant, p_grant, p_agent, p_owner, 1, 'active', p_class, p_expires, p_terms, NULL)
      ON CONFLICT DO NOTHING;
  ELSE
    UPDATE agents.agent_grant g SET version = p_version, state = 'active', max_data_class = p_class,
        expires_at = p_expires, terms = p_terms
      WHERE g.tenant_id = p_tenant AND g.grant_id = p_grant AND g.version = p_version - 1 AND g.agent_id = p_agent
        AND g.owner_id = p_owner AND g.state <> 'revoked';
  END IF;
  GET DIAGNOSTICS done = ROW_COUNT;
  IF done <> 1 THEN RAISE EXCEPTION USING ERRCODE = 'AG077', MESSAGE = 'grant_raced'; END IF;
  PERFORM agents.end_open_runs(p_tenant, p_grant, NULL, 'grant_changed');
  RETURN head;
END $$;
-- A stop never weakens an earlier one: a killed grant that is paused stays killed. Then nothing changes. A second kill or
-- suspension counts as a new stop, so a release that was decided before it is stale. A suspension of a held agent counts for
-- the hold, which outlives the grant. A kill is for the agent: it holds the agent and stops the grant the agent has now, also
-- when an earlier, revoked one was named.
CREATE FUNCTION agents.stop_grant(p_tenant text, p_seen bigint, p_grant text, p_state text) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE head bigint; target text := p_grant; whom text; was text;
  ranks text[] := ARRAY['active', 'paused', 'expired', 'suspended', 'killed', 'revoked'];
BEGIN
  head := agents.begin_write(p_tenant, p_seen);
  SELECT g.agent_id, g.state INTO whom, was FROM agents.agent_grant g WHERE g.tenant_id = p_tenant AND g.grant_id = p_grant;
  IF whom IS NULL THEN RAISE EXCEPTION USING ERRCODE = 'AG077', MESSAGE = 'grant_unknown'; END IF;
  IF (array_position(ranks, p_state) > 1) IS NOT TRUE THEN RAISE EXCEPTION 'not a stop'; END IF;
  IF p_state = 'killed' THEN
    INSERT INTO agents.agent_hold VALUES (p_tenant, whom, 'killed', head)
      ON CONFLICT (tenant_id, agent_id) DO UPDATE SET why = 'killed', n = excluded.n;
    SELECT g.grant_id, g.state INTO target, was FROM agents.agent_grant g
      WHERE g.tenant_id = p_tenant AND g.agent_id = whom AND g.state <> 'revoked';
  END IF;
  IF p_state = 'suspended' THEN
    UPDATE agents.agent_hold h SET n = head WHERE h.tenant_id = p_tenant AND h.agent_id = whom;
  END IF;
  IF array_position(ranks, p_state) > array_position(ranks, was) OR p_state = was AND p_state IN ('suspended', 'killed') THEN
    UPDATE agents.agent_grant g SET state = p_state, version = g.version + 1, stopped = head
      WHERE g.tenant_id = p_tenant AND g.grant_id = target;
  END IF;
  PERFORM agents.end_open_runs(p_tenant, target, NULL, 'grant_' || p_state);
  RETURN head;
END $$;
-- On the owner's own grant, exactly as it is now. The same owner may confirm a later version. A schedule that another than
-- its owner stopped, or that a restore turned off, comes back only as a release that names the number in `held`.
CREATE FUNCTION agents.confirm_schedule(p_tenant text, p_seen bigint, p_schedule text, p_version bigint, p_owner text,
    p_agent text, p_grant text, p_grant_version bigint, p_start bigint, p_cadence bigint, p_window bigint,
    p_session_version bigint, p_release bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE head bigint; done bigint; halted bigint;
BEGIN
  head := agents.begin_write(p_tenant, p_seen);
  IF NOT EXISTS (SELECT FROM agents.agent_grant g WHERE g.tenant_id = p_tenant AND g.grant_id = p_grant
      AND g.agent_id = p_agent AND g.owner_id = p_owner AND g.version = p_grant_version AND g.state = 'active'
      AND agents.now_s() < g.expires_at) THEN
    RAISE EXCEPTION USING ERRCODE = 'AG077', MESSAGE = 'grant_other';
  END IF;
  SELECT c.held INTO halted FROM agents.confirmed_schedule c WHERE c.tenant_id = p_tenant AND c.schedule_id = p_schedule;
  IF p_release IS NULL AND halted IS NOT NULL THEN
    RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'schedule_stopped';
  END IF;
  IF p_release IS NOT NULL AND p_release IS DISTINCT FROM halted THEN
    RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'release_stale';
  END IF;
  INSERT INTO agents.confirmed_schedule AS s VALUES (p_tenant, p_schedule, p_version, p_owner, p_agent, p_grant,
      p_grant_version, p_start, p_cadence, p_window, p_session_version, true, NULL)
    ON CONFLICT (tenant_id, schedule_id) DO UPDATE SET version = excluded.version, agent_id = excluded.agent_id,
      grant_id = excluded.grant_id, grant_version = excluded.grant_version, start_at = excluded.start_at,
      cadence_s = excluded.cadence_s, window_s = excluded.window_s, session_version = excluded.session_version, active = true,
      held = NULL
    WHERE excluded.version > s.version AND excluded.owner_id = s.owner_id;
  GET DIAGNOSTICS done = ROW_COUNT;
  IF done <> 1 THEN RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'schedule_raced'; END IF;
  PERFORM agents.end_open_runs(p_tenant, NULL, p_schedule, 'schedule_changed');
  RETURN head;
END $$;
CREATE FUNCTION agents.stop_schedule(p_tenant text, p_seen bigint, p_schedule text, p_by_owner boolean) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE head bigint;
BEGIN
  head := agents.begin_write(p_tenant, p_seen);
  UPDATE agents.confirmed_schedule s SET active = false, held = CASE WHEN p_by_owner IS TRUE THEN s.held ELSE head END
    WHERE s.tenant_id = p_tenant AND s.schedule_id = p_schedule;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'schedule_unknown'; END IF;
  PERFORM agents.end_open_runs(p_tenant, NULL, p_schedule, 'schedule_off');
  RETURN head;
END $$;

-- Runs ---------------------------------------------------------------------------------------------------------------
-- The caller names a slot of a schedule and the owner's session version. All else comes from what the owner confirmed, from
-- the grant and from the login, so there is no field to put another person, agent, grant, thread or runtime in.
-- A moment runs once, however that run ended and whatever version the schedule has now: a cancelled run may have done a part
-- of its work. After an edit only moments later than the last one that ran are left.
CREATE FUNCTION agents.start_scheduled(p_tenant text, p_seen bigint, p_schedule text, p_version bigint, p_slot bigint,
    p_session_version bigint, OUT head bigint, OUT run agents.agent_run)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE s agents.confirmed_schedule; me text; since numeric; at bigint; due bigint;
BEGIN
  head := agents.begin_write(p_tenant, p_seen);
  at := agents.now_s();  -- after the wait for the company's turn
  SELECT l.runtime_id INTO me FROM agents.runtime_login l WHERE l.login = session_user;
  IF me IS NULL THEN RAISE EXCEPTION 'this login has no runtime account'; END IF;
  SELECT c.* INTO s FROM agents.confirmed_schedule c WHERE c.tenant_id = p_tenant AND c.schedule_id = p_schedule;
  IF s.schedule_id IS NULL THEN RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'schedule_unknown'; END IF;
  IF NOT s.active THEN RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'schedule_off'; END IF;
  IF p_version IS DISTINCT FROM s.version THEN RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'schedule_other'; END IF;
  IF p_session_version IS DISTINCT FROM s.session_version THEN
    RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'confirmation_ended';
  END IF;
  since := at - s.start_at - p_slot::numeric * s.cadence_s;  -- numeric: a huge slot is refused, not an overflow
  IF (p_slot >= 0 AND since >= 0 AND since < s.window_s) IS NOT TRUE THEN
    RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'slot_not_due';
  END IF;
  due := at - since;
  IF due <= (SELECT h.reopened_at FROM agents.company_head h WHERE h.tenant_id = p_tenant) THEN
    RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'slot_before_restore';
  END IF;
  IF due <= (SELECT max(r.due_at) FROM agents.agent_run r WHERE r.tenant_id = p_tenant AND r.schedule_id = p_schedule) THEN
    RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'slot_used';
  END IF;
  IF NOT EXISTS (SELECT FROM agents.agent_grant g WHERE g.tenant_id = p_tenant AND g.grant_id = s.grant_id
      AND g.owner_id = s.owner_id AND g.version = s.grant_version AND g.state = 'active' AND at < g.expires_at) THEN
    RAISE EXCEPTION USING ERRCODE = 'AG077', MESSAGE = 'grant_other';
  END IF;
  INSERT INTO agents.agent_run AS r (tenant_id, run_id, runtime_id, agent_id, grant_id, grant_version, on_behalf_of,
      obo_session_version, started_at, schedule_id, due_at)
    VALUES (p_tenant, format('srun_%s_v%s_%s', p_schedule, p_version, due), me, s.agent_id, s.grant_id,
      s.grant_version, s.owner_id, s.session_version, at, p_schedule, due)
    ON CONFLICT DO NOTHING RETURNING r.* INTO run;
  IF run.run_id IS NULL THEN RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'run_open'; END IF;
END $$;
-- One conditional write. The row lock orders it with an end: whichever comes second finds the version moved.
CREATE FUNCTION agents.claim_mint(p_tenant text, p_seen bigint, p_run text, p_version bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM agents.enter(p_tenant, p_seen);
  UPDATE agents.agent_run r SET version = r.version + 1
    WHERE r.tenant_id = p_tenant AND r.run_id = p_run AND r.version = p_version AND r.status = 'running';
  RETURN FOUND;
END $$;
-- `ended` is false when the run had ended before: the first end stands. Another account's run reads as unknown.
CREATE FUNCTION agents.finish(p_tenant text, p_seen bigint, p_run text, p_why text, p_runtime text, OUT head bigint,
    OUT ended boolean) LANGUAGE plpgsql AS $$
BEGIN
  head := agents.begin_write(p_tenant, p_seen);
  IF p_why IS NULL OR p_why NOT IN ('completed', 'failed', 'cancelled', 'killed', 'revoked') THEN RAISE EXCEPTION 'not an end'; END IF;
  IF NOT EXISTS (SELECT FROM agents.agent_run r WHERE r.tenant_id = p_tenant AND r.run_id = p_run
      AND r.runtime_id = coalesce(p_runtime, r.runtime_id)) THEN
    RAISE EXCEPTION USING ERRCODE = 'AG079', MESSAGE = 'run_unknown';
  END IF;
  UPDATE agents.agent_run r SET version = r.version + 1, end_reason = p_why,
      status = CASE WHEN p_why IN ('completed', 'failed') THEN 'finished' ELSE 'cancelled' END
    WHERE r.tenant_id = p_tenant AND r.run_id = p_run AND r.status = 'running';
  ended := FOUND;
END $$;
CREATE FUNCTION agents.end_own_run(p_tenant text, p_seen bigint, p_run text, p_why text, OUT head bigint, OUT ended boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE me text;
BEGIN
  SELECT l.runtime_id INTO me FROM agents.runtime_login l WHERE l.login = session_user;
  IF me IS NULL THEN RAISE EXCEPTION 'this login has no runtime account'; END IF;
  SELECT f.head, f.ended INTO head, ended FROM agents.finish(p_tenant, p_seen, p_run, p_why, me) f;
END $$;
CREATE FUNCTION agents.end_any_run(p_tenant text, p_seen bigint, p_run text, p_why text, OUT head bigint, OUT ended boolean)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT f.head, f.ended FROM agents.finish(p_tenant, p_seen, p_run, p_why, NULL) f;
$$;
-- Runs too old for a token (600 s, RUN_MAX_AGE), or dated ahead by as much: their process is gone.
CREATE FUNCTION agents.stale_companies() RETURNS SETOF text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM set_config('agents.tenant', '*', true);
  RETURN QUERY SELECT DISTINCT r.tenant_id FROM agents.agent_run r
    WHERE r.status = 'running' AND abs(r.started_at - agents.now_s()) > 600;
END $$;
CREATE FUNCTION agents.sweep_company(p_tenant text, p_seen bigint, OUT head bigint, OUT runs text[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  head := agents.begin_write(p_tenant, p_seen);
  WITH gone AS (
    UPDATE agents.agent_run r SET status = 'finished', version = r.version + 1, end_reason = 'swept'
      WHERE r.tenant_id = p_tenant AND r.status = 'running' AND abs(r.started_at - agents.now_s()) > 600 RETURNING r.run_id)
  SELECT coalesce(array_agg(gone.run_id), '{}') INTO runs FROM gone;
END $$;

-- The way back after an old copy was restored, by an administrator and for one company: no service login may run it.
-- `p_witness` is the witness's number. Nothing is trusted to be still allowed: open runs end, grants are suspended,
-- schedules are off, and each comes back only as a release, because a kill or a stop may be among the lost writes. Versions
-- of grants go above any that the lost writes can have used (each write raises one by 1); a schedule's version comes from
-- the caller, so there it is the run id, with its due moment, that cannot repeat. No moment due until now runs again.
CREATE FUNCTION agents.reopen_company(p_tenant text, p_witness bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE lost bigint;
BEGIN
  PERFORM agents.enter(p_tenant, 0);
  INSERT INTO agents.company_head (tenant_id, n) VALUES (p_tenant, 0) ON CONFLICT DO NOTHING;
  SELECT p_witness - h.n INTO lost FROM agents.company_head h WHERE h.tenant_id = p_tenant FOR UPDATE;
  IF (lost > 0) IS NOT TRUE THEN RAISE EXCEPTION 'this company is not behind its witness'; END IF;
  UPDATE agents.agent_run r SET status = 'cancelled', version = r.version + 1, end_reason = 'restored'
    WHERE r.tenant_id = p_tenant AND r.status = 'running';
  UPDATE agents.confirmed_schedule s SET active = false, held = p_witness + 1, version = s.version + lost + 1
    WHERE s.tenant_id = p_tenant;
  UPDATE agents.agent_grant g SET version = g.version + lost + 1, stopped = p_witness + 1,
      state = CASE WHEN g.state IN ('revoked', 'killed') THEN g.state ELSE 'suspended' END WHERE g.tenant_id = p_tenant;
  INSERT INTO agents.agent_hold AS h SELECT DISTINCT p_tenant, g.agent_id, 'restored', p_witness + 1
    FROM agents.agent_grant g WHERE g.tenant_id = p_tenant
    ON CONFLICT (tenant_id, agent_id) DO UPDATE SET n = excluded.n;  -- a kill stays a kill
  UPDATE agents.company_head h SET n = p_witness + 1, reopened_at = agents.now_s() WHERE h.tenant_id = p_tenant;
  RETURN p_witness + 1;
END $$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA agents FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE agents_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;  -- for later migrations
GRANT USAGE ON SCHEMA agents TO agents_runtime, agents_control, agents_identity;
GRANT EXECUTE ON FUNCTION agents.region TO agents_runtime, agents_control, agents_identity;
GRANT EXECUTE ON FUNCTION agents.start_scheduled, agents.end_own_run TO agents_runtime;
GRANT EXECUTE ON FUNCTION agents.end_any_run, agents.stop_grant, agents.stop_schedule, agents.stale_companies,
  agents.sweep_company TO agents_control;
GRANT EXECUTE ON FUNCTION agents.grant_of, agents.stop_of, agents.schedule_of, agents.run_of, agents.heads, agents.put_grant,
  agents.confirm_schedule, agents.claim_mint TO agents_identity;
COMMIT;
