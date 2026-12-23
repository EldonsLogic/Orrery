-- PLT-011, ADR-0138: regional budget store. Run once per region database by an administrator, stopping at the first
-- error (psql -v ON_ERROR_STOP=1), then stamp the region once (README, "PostgreSQL budget store").
-- All access is through the functions below: they run as the no-login owner role, and the gateway's role
-- (gateway_budget_runtime) may only execute them. It has no right on any table.
-- Lock order: layers run, grant, session, tenant, platform, then attribution (agent, grant), then platform_overrun.
-- A commit locks its hold row before the layers. A reservation locks the layers first and adds its hold row last,
-- which nobody can wait for: no other transaction sees it yet. Time is this database's clock, read after the locks.
-- Money is bigint micro-USD, never a float.
BEGIN;
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'gateway_budget_owner') THEN
    CREATE ROLE gateway_budget_owner NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'gateway_budget_runtime') THEN
    CREATE ROLE gateway_budget_runtime NOLOGIN;
  END IF;
END $$;
-- Roles are shared by every database of a cluster, so a login must be let into its own region's database by name.
DO $$ BEGIN
  EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', current_database());
  IF has_database_privilege('public', current_database(), 'CONNECT') THEN  -- only a warning if not the database owner
    RAISE EXCEPTION 'run this as the owner of the database';
  END IF;
END $$;
GRANT gateway_budget_owner TO CURRENT_USER;
CREATE SCHEMA gateway_budget AUTHORIZATION gateway_budget_owner;
SET LOCAL ROLE gateway_budget_owner;

CREATE TABLE gateway_budget.store_region (
  one boolean PRIMARY KEY DEFAULT true CHECK (one),
  region text NOT NULL CHECK (region <> '')
);
-- owner_id is the tenant, or '' for the shared platform layer, so equal session or run ids never meet across tenants.
CREATE TABLE gateway_budget.layer (
  kind text NOT NULL CHECK (kind IN ('platform', 'tenant', 'session', 'grant', 'run')),
  owner_id text NOT NULL CHECK ((kind = 'platform') = (owner_id = '')),
  layer_id text NOT NULL,
  spent_cost bigint NOT NULL DEFAULT 0 CHECK (spent_cost >= 0),
  spent_tokens bigint NOT NULL DEFAULT 0 CHECK (spent_tokens >= 0),
  overrun_cost bigint NOT NULL DEFAULT 0,  -- platform layer only: the sum of platform_overrun
  overrun_tokens bigint NOT NULL DEFAULT 0,
  PRIMARY KEY (kind, owner_id, layer_id)
);
CREATE TABLE gateway_budget.platform_overrun (
  tenant_id text PRIMARY KEY,
  cost bigint NOT NULL,
  tokens bigint NOT NULL
);
-- An ended hold stays as a record until `sweep` prunes it: it answers a retry of the operation that ended it, and an
-- 'expired' one can still take a late commit.
CREATE TABLE gateway_budget.hold (
  hold_id text PRIMARY KEY,
  tenant_id text NOT NULL CHECK (tenant_id <> ''),
  cost bigint NOT NULL CHECK (cost >= 0),
  tokens bigint NOT NULL CHECK (tokens >= 0),
  agent_id text,
  grant_id text,
  expires_at timestamptz NOT NULL,
  state text NOT NULL CHECK (state IN ('open', 'expired', 'released', 'committed')),
  ended_at timestamptz,
  request jsonb NOT NULL,  -- the whole request that made the hold: a retry must be the same one
  op_id text,
  spent_cost bigint,
  spent_tokens bigint,
  late boolean,
  over_cost bigint,
  over_tokens bigint,
  platform_over_cap boolean,
  CHECK ((state = 'open') = (ended_at IS NULL))
);
CREATE INDEX hold_open ON gateway_budget.hold (expires_at) WHERE state = 'open';
CREATE INDEX hold_ended ON gateway_budget.hold (ended_at) WHERE state <> 'open';
CREATE INDEX hold_tenant_open ON gateway_budget.hold (tenant_id) WHERE state = 'open';
-- The layers of each hold not yet committed or released. A layer's held amount is the sum of its rows here that have
-- not expired, so a hold left by a crashed gateway stops counting at its TTL with no sweeper running.
CREATE TABLE gateway_budget.hold_layer (
  hold_id text NOT NULL REFERENCES gateway_budget.hold ON DELETE CASCADE,
  kind text NOT NULL,
  owner_id text NOT NULL,
  layer_id text NOT NULL,
  cost bigint NOT NULL,
  tokens bigint NOT NULL,
  max_cost bigint,
  max_tokens bigint,
  expires_at timestamptz NOT NULL,
  PRIMARY KEY (hold_id, kind)
);
CREATE INDEX hold_layer_live ON gateway_budget.hold_layer (kind, owner_id, layer_id, expires_at);
CREATE TABLE gateway_budget.attribution (
  tenant_id text NOT NULL,
  dim text NOT NULL CHECK (dim IN ('agent', 'grant')),
  id text NOT NULL,
  cost bigint NOT NULL,
  tokens bigint NOT NULL,
  PRIMARY KEY (tenant_id, dim, id)
);

CREATE FUNCTION gateway_budget.check_region(p_region text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT FROM gateway_budget.store_region r WHERE r.region = p_region) THEN
    RAISE EXCEPTION 'budget store belongs to another region';
  END IF;
END $$;

-- unnest() would fill a short array with NULL, and a NULL cap means no cap.
CREATE FUNCTION gateway_budget.check_layers(p_kinds text[], p_ids text[], p_max_cost bigint[], p_max_tokens bigint[])
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF num_nulls(p_kinds, p_ids, p_max_cost, p_max_tokens) > 0
     OR num_nulls(VARIADIC p_kinds) > 0 OR num_nulls(VARIADIC p_ids) > 0
     OR cardinality(p_ids) <> cardinality(p_kinds) OR cardinality(p_max_cost) <> cardinality(p_kinds)
     OR cardinality(p_max_tokens) <> cardinality(p_kinds) THEN
    RAISE EXCEPTION 'bad budget layers';
  END IF;
END $$;

CREATE FUNCTION gateway_budget.layers_of(p_tenant text, p_kinds text[], p_ids text[], p_max_cost bigint[],
    p_max_tokens bigint[])
RETURNS TABLE (ord bigint, kind text, owner_id text, layer_id text, max_cost bigint, max_tokens bigint)
LANGUAGE sql IMMUTABLE AS $$
  SELECT u.ord, u.k, CASE WHEN u.k = 'platform' THEN '' ELSE p_tenant END,
         CASE WHEN u.k = 'platform' THEN 'platform' ELSE u.i END, u.c, u.t
  FROM unnest(p_kinds, p_ids, p_max_cost, p_max_tokens) WITH ORDINALITY AS u (k, i, c, t, ord)
$$;

CREATE FUNCTION gateway_budget.lock_layer(p_kind text, p_owner text, p_id text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO gateway_budget.layer (kind, owner_id, layer_id) VALUES (p_kind, p_owner, p_id) ON CONFLICT DO NOTHING;
  PERFORM FROM gateway_budget.layer l
    WHERE l.kind = p_kind AND l.owner_id = p_owner AND l.layer_id = p_id FOR UPDATE;
END $$;

CREATE FUNCTION gateway_budget.lock_rank(p_kind text) RETURNS int LANGUAGE sql IMMUTABLE AS
$$ SELECT array_position(ARRAY['run', 'grant', 'session', 'tenant', 'platform'], p_kind) $$;

-- Spent plus live holds, minus every other tenant's overrun (contract section 6.4).
CREATE FUNCTION gateway_budget.current_use(p_kind text, p_owner text, p_id text, p_tenant text, p_now timestamptz,
    OUT cost bigint, OUT tokens bigint) LANGUAGE sql STABLE AS $$
  SELECT (coalesce(l.c, 0) + coalesce(o.c, 0) + h.c)::bigint, (coalesce(l.t, 0) + coalesce(o.t, 0) + h.t)::bigint
  FROM (SELECT coalesce(sum(x.cost), 0) AS c, coalesce(sum(x.tokens), 0) AS t FROM gateway_budget.hold_layer x
        WHERE x.kind = p_kind AND x.owner_id = p_owner AND x.layer_id = p_id AND x.expires_at > p_now) h
  LEFT JOIN (SELECT x.spent_cost - x.overrun_cost AS c, x.spent_tokens - x.overrun_tokens AS t
             FROM gateway_budget.layer x
             WHERE x.kind = p_kind AND x.owner_id = p_owner AND x.layer_id = p_id) l ON true
  LEFT JOIN (SELECT x.cost AS c, x.tokens AS t FROM gateway_budget.platform_overrun x
             WHERE p_kind = 'platform' AND x.tenant_id = p_tenant) o ON true
$$;

CREATE FUNCTION gateway_budget.reserve(p_region text, p_hold_id text, p_tenant text, p_kinds text[], p_ids text[],
    p_max_cost bigint[], p_max_tokens bigint[], p_cost bigint, p_tokens bigint, p_agent text, p_grant text,
    p_ttl interval, OUT status text, OUT hold_id text, OUT expires_at timestamptz, OUT scope text,
    OUT limit_kind text, OUT limit_value bigint, OUT current_value bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE
  l record; h gateway_budget.hold; v_now timestamptz; v_cost bigint; v_tokens bigint;
  v_zero boolean := p_cost = 0 AND p_tokens = 0;
  v_request jsonb := jsonb_build_array('reserve', p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens, p_cost, p_tokens,
                                       p_agent, p_grant, extract(epoch FROM p_ttl));
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  PERFORM gateway_budget.check_layers(p_kinds, p_ids, p_max_cost, p_max_tokens);
  -- The cap check must see what was committed while this call waited for the layer locks.
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'a reservation needs read committed isolation';
  END IF;
  IF p_ttl IS NULL OR p_ttl <= interval '0' THEN RAISE EXCEPTION 'a hold needs a positive ttl'; END IF;
  FOR l IN SELECT * FROM gateway_budget.layers_of(p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens) x
           ORDER BY gateway_budget.lock_rank(x.kind) LOOP
    PERFORM gateway_budget.lock_layer(l.kind, l.owner_id, l.layer_id);
  END LOOP;
  hold_id := p_hold_id;
  v_now := clock_timestamp();
  -- A retry of a reservation that did succeed: answered before the cap check, which its own hold could fail. Once
  -- expired it holds nothing: its room may be taken.
  SELECT * INTO h FROM gateway_budget.hold x WHERE x.hold_id = p_hold_id;
  IF FOUND THEN
    IF h.request <> v_request THEN RAISE EXCEPTION 'hold id already used'; END IF;
    IF h.state <> 'open' OR h.expires_at <= v_now THEN RAISE EXCEPTION 'the hold has ended'; END IF;
    status := 'held'; expires_at := h.expires_at;
    RETURN;
  END IF;
  FOR l IN SELECT * FROM gateway_budget.layers_of(p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens) x
           ORDER BY x.ord LOOP
    SELECT u.cost, u.tokens INTO v_cost, v_tokens
      FROM gateway_budget.current_use(l.kind, l.owner_id, l.layer_id, p_tenant, v_now) u;
    IF v_cost + p_cost > l.max_cost OR (p_cost = 0 AND l.max_cost = 0 AND p_tokens > 0)
       OR (v_zero AND v_cost >= l.max_cost) THEN
      limit_kind := 'cost_micro_usd'; limit_value := l.max_cost; current_value := v_cost;
    ELSIF v_tokens + p_tokens > l.max_tokens OR (v_zero AND v_tokens >= l.max_tokens) THEN
      limit_kind := 'total_tokens'; limit_value := l.max_tokens; current_value := v_tokens;
    ELSE
      CONTINUE;
    END IF;
    status := 'exceeded'; scope := l.kind;
    IF l.kind = 'platform' THEN limit_value := 0; current_value := 0; END IF;  -- they include other tenants
    RETURN;
  END LOOP;
  expires_at := v_now + p_ttl;
  INSERT INTO gateway_budget.hold (hold_id, tenant_id, cost, tokens, agent_id, grant_id, expires_at, state, request)
    VALUES (p_hold_id, p_tenant, p_cost, p_tokens, p_agent, p_grant, reserve.expires_at, 'open', v_request);
  INSERT INTO gateway_budget.hold_layer
    SELECT p_hold_id, x.kind, x.owner_id, x.layer_id, p_cost, p_tokens, x.max_cost, x.max_tokens, reserve.expires_at
    FROM gateway_budget.layers_of(p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens) x;
  status := 'held';
END $$;

-- p_op names one commit operation: a retry of it gets the stored answer, any other second commit 'not_found'. The same
-- p_op with another amount is an error, never 'not_found', which the gateway answers by charging again.
CREATE FUNCTION gateway_budget.commit_hold(p_region text, p_hold_id text, p_tenant text, p_op text, p_cost bigint,
    p_tokens bigint, OUT status text, OUT hold_id text, OUT late boolean, OUT over_cost bigint,
    OUT over_tokens bigint, OUT platform_over_cap boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE
  l record; h gateway_budget.hold; v_now timestamptz; v_spent_cost bigint; v_spent_tokens bigint; v_over boolean;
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
  over_cost := CASE WHEN late THEN p_cost ELSE greatest(0, p_cost - h.cost) END;
  over_tokens := CASE WHEN late THEN p_tokens ELSE greatest(0, p_tokens - h.tokens) END;
  v_over := over_cost > 0 OR over_tokens > 0;
  platform_over_cap := false;
  INSERT INTO gateway_budget.attribution AS a (tenant_id, dim, id, cost, tokens)
    SELECT p_tenant, 'agent', h.agent_id, p_cost, p_tokens WHERE h.agent_id IS NOT NULL
    ON CONFLICT (tenant_id, dim, id) DO UPDATE SET cost = a.cost + p_cost, tokens = a.tokens + p_tokens;
  INSERT INTO gateway_budget.attribution AS a (tenant_id, dim, id, cost, tokens)
    SELECT p_tenant, 'grant', h.grant_id, p_cost, p_tokens WHERE h.grant_id IS NOT NULL
    ON CONFLICT (tenant_id, dim, id) DO UPDATE SET cost = a.cost + p_cost, tokens = a.tokens + p_tokens;
  FOR l IN SELECT * FROM gateway_budget.hold_layer x WHERE x.hold_id = p_hold_id LOOP
    UPDATE gateway_budget.layer x
      SET spent_cost = x.spent_cost + p_cost, spent_tokens = x.spent_tokens + p_tokens,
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
        AND NOT (coalesce(v_spent_cost - p_cost > l.max_cost, false)
                 OR coalesce(v_spent_tokens - p_tokens > l.max_tokens, false));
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

-- Spend that had no hold: a zero hold made and committed in one transaction. The hold id is the operation id.
CREATE FUNCTION gateway_budget.charge_unreserved(p_region text, p_hold_id text, p_tenant text, p_kinds text[],
    p_ids text[], p_max_cost bigint[], p_max_tokens bigint[], p_cost bigint, p_tokens bigint, p_agent text,
    p_grant text, p_late boolean, OUT status text, OUT hold_id text, OUT late boolean, OUT over_cost bigint,
    OUT over_tokens bigint, OUT platform_over_cap boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE
  v_request jsonb := jsonb_build_array('charge', p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens, p_cost, p_tokens,
                                       p_agent, p_grant, p_late);
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  PERFORM gateway_budget.check_layers(p_kinds, p_ids, p_max_cost, p_max_tokens);
  INSERT INTO gateway_budget.hold AS x (hold_id, tenant_id, cost, tokens, agent_id, grant_id, expires_at, state,
      ended_at, request)
    VALUES (p_hold_id, p_tenant, 0, 0, p_agent, p_grant, 'infinity', CASE WHEN p_late THEN 'expired' ELSE 'open' END,
            CASE WHEN p_late THEN clock_timestamp() END, v_request)
    ON CONFLICT DO NOTHING;
  IF FOUND THEN
    INSERT INTO gateway_budget.hold_layer
      SELECT p_hold_id, x.kind, x.owner_id, x.layer_id, 0, 0, x.max_cost, x.max_tokens, 'infinity'
      FROM gateway_budget.layers_of(p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens) x;
  ELSIF NOT EXISTS (SELECT FROM gateway_budget.hold x WHERE x.hold_id = p_hold_id AND x.request = v_request) THEN
    RAISE EXCEPTION 'charge id already used';
  END IF;
  SELECT c.* INTO status, hold_id, late, over_cost, over_tokens, platform_over_cap
    FROM gateway_budget.commit_hold(p_region, p_hold_id, p_tenant, p_hold_id, p_cost, p_tokens) c;
END $$;

-- No layer lock: it only lowers the held amount, so a concurrent reservation can at worst be refused.
CREATE FUNCTION gateway_budget.release_hold(p_region text, p_hold_id text, p_tenant text, p_op text,
    OUT released boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
DECLARE h gateway_budget.hold;
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  SELECT * INTO h FROM gateway_budget.hold x WHERE x.hold_id = p_hold_id AND x.tenant_id = p_tenant FOR UPDATE;
  released := FOUND AND (h.state = 'open' OR (h.state = 'released' AND h.op_id = p_op));
  IF released AND h.state = 'open' THEN
    DELETE FROM gateway_budget.hold_layer x WHERE x.hold_id = p_hold_id;
    UPDATE gateway_budget.hold x SET state = 'released', ended_at = clock_timestamp(), op_id = p_op
      WHERE x.hold_id = p_hold_id;
  END IF;
END $$;

-- NULL in a column: no layer caps that dimension.
CREATE FUNCTION gateway_budget.headroom(p_region text, p_tenant text, p_kinds text[], p_ids text[],
    p_max_cost bigint[], p_max_tokens bigint[], OUT cost bigint, OUT tokens bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  PERFORM gateway_budget.check_layers(p_kinds, p_ids, p_max_cost, p_max_tokens);
  -- greatest() skips NULL, so it must not see a layer with no cap: that layer would read as no room at all.
  SELECT CASE WHEN count(l.max_cost) > 0 THEN greatest(0, min(l.max_cost - u.cost)) END,
         CASE WHEN count(l.max_tokens) > 0 THEN greatest(0, min(l.max_tokens - u.tokens)) END INTO cost, tokens
    FROM gateway_budget.layers_of(p_tenant, p_kinds, p_ids, p_max_cost, p_max_tokens) l
    CROSS JOIN LATERAL gateway_budget.current_use(l.kind, l.owner_id, l.layer_id, p_tenant, clock_timestamp()) u;
END $$;

-- Housekeeping only: caps never depend on it. Marks holds past their TTL and prunes ended ones after the retention,
-- at most 1000 of each per call.
CREATE FUNCTION gateway_budget.sweep(p_region text, p_retention interval) RETURNS SETOF text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, gateway_budget, pg_temp AS $$
BEGIN
  PERFORM gateway_budget.check_region(p_region);
  DELETE FROM gateway_budget.hold d WHERE d.hold_id IN (
    SELECT x.hold_id FROM gateway_budget.hold x
    WHERE x.state <> 'open' AND x.ended_at < clock_timestamp() - greatest(p_retention, interval '5 minutes')
    ORDER BY x.ended_at LIMIT 1000 FOR UPDATE SKIP LOCKED);
  RETURN QUERY UPDATE gateway_budget.hold d SET state = 'expired', ended_at = clock_timestamp() WHERE d.hold_id IN (
    SELECT x.hold_id FROM gateway_budget.hold x WHERE x.state = 'open' AND x.expires_at <= clock_timestamp()
    ORDER BY x.expires_at LIMIT 1000 FOR UPDATE SKIP LOCKED) RETURNING d.hold_id;
END $$;

CREATE FUNCTION gateway_budget.attribution_of(p_region text, p_tenant text)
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
               WHERE x.tenant_id = p_tenant AND x.state = 'open' AND x.expires_at > clock_timestamp()
                 AND d.id IS NOT NULL
               GROUP BY d.dim, d.id) h ON a.dim = h.dim AND a.id = h.id;
END $$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA gateway_budget FROM PUBLIC;
-- The same for functions the owner role makes in later migrations. With IN SCHEMA this would change nothing: defaults
-- set for a schema can only add rights.
ALTER DEFAULT PRIVILEGES FOR ROLE gateway_budget_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
GRANT USAGE ON SCHEMA gateway_budget TO gateway_budget_runtime;
GRANT EXECUTE ON FUNCTION gateway_budget.reserve, gateway_budget.commit_hold, gateway_budget.charge_unreserved,
  gateway_budget.release_hold, gateway_budget.headroom, gateway_budget.sweep, gateway_budget.attribution_of
  TO gateway_budget_runtime;
COMMIT;
