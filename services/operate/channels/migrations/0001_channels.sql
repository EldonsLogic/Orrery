-- OPR-015, ADR-0151: consent, phone links, claims, message budget, settings and the inbox of one country region.
-- Run once per region database by an administrator who owns the database, stopping at the first error
-- (psql -v ON_ERROR_STOP=1), then INSERT INTO channels.store (region) VALUES ('<region>'), and GRANT CONNECT ON DATABASE
-- to the service's login: this script takes CONNECT away from PUBLIC, and so from every other login of this database.
-- Two guards keep companies apart. The service's role (channels_runtime) has no right on any table: it may only
-- execute the functions below, and each names the company it works for. Row-level security then hides every other
-- company's rows from that function too, so one that forgets its filter still finds nothing. Only `anywhere` lifts it:
-- a phone number is unique in the whole region, a STOP names a number and not a company, and `sweep` cleans up for all.
-- Every function gives a repeated call the answer of the first one. Times are the caller's clock, epoch seconds.
BEGIN;
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'channels_owner') THEN CREATE ROLE channels_owner NOLOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'channels_runtime') THEN CREATE ROLE channels_runtime NOLOGIN; END IF;
  EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', current_database());
  IF has_database_privilege('public', current_database(), 'CONNECT') THEN  -- only a warning if not the database owner
    RAISE EXCEPTION 'run this as the owner of the database';
  END IF;
END $$;
GRANT channels_owner TO CURRENT_USER;
CREATE SCHEMA channels AUTHORIZATION channels_owner;
SET LOCAL ROLE channels_owner;

CREATE TABLE channels.store (
  one boolean PRIMARY KEY DEFAULT true CHECK (one),
  region text NOT NULL CHECK (region <> ''),
  version integer NOT NULL DEFAULT 1
);
-- Platform settings, written by an administrator after a review. Empty tables refuse every send.
CREATE TABLE channels.push_host (host text PRIMARY KEY);
CREATE TABLE channels.send_limit (channel text PRIMARY KEY, seconds double precision NOT NULL);
CREATE TABLE channels.tenant_setting (
  tenant_id text PRIMARY KEY,
  whatsapp_cleared boolean NOT NULL DEFAULT false,
  push_enabled boolean NOT NULL DEFAULT false,
  whatsapp_units bigint NOT NULL DEFAULT 0 CHECK (whatsapp_units >= 0)  -- per calendar month, UTC
);
CREATE TABLE channels.consent (
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  consent_id text NOT NULL UNIQUE,
  tenant_id text NOT NULL,
  user_id text NOT NULL,
  channel text NOT NULL,
  purpose text NOT NULL,
  granted_at double precision NOT NULL,
  granted_by text NOT NULL CHECK (granted_by = user_id),  -- nobody consents for somebody else
  text_version text NOT NULL,
  language text NOT NULL CHECK (language IN ('en', 'ar')),
  revoked_at double precision,
  revoked_by text
);
CREATE INDEX consent_newest ON channels.consent (tenant_id, user_id, channel, purpose, seq DESC);
-- One row per person and channel. Ending a link wipes the address and its hash. Only a STOP leaves the hash behind, as
-- `stopped_hash`, so that the same STOP sent again still finds whose link it ended.
CREATE TABLE channels.binding (
  tenant_id text NOT NULL,
  user_id text NOT NULL,
  channel text NOT NULL,
  consent_id text NOT NULL REFERENCES channels.consent (consent_id),
  member_version bigint NOT NULL,
  roles text[] NOT NULL CHECK (cardinality(roles) > 0),  -- the person's roles when they made the link
  verified_at double precision NOT NULL,
  address_sealed bytea,
  address_hash text,
  stopped_hash text,
  ended_at double precision,
  end_reason text,
  PRIMARY KEY (tenant_id, user_id, channel),
  CHECK (num_nulls(address_sealed, address_hash) = CASE WHEN ended_at IS NULL THEN 0 ELSE 2 END)
);
CREATE UNIQUE INDEX binding_one_person ON channels.binding (channel, address_hash);
CREATE INDEX binding_stopped ON channels.binding (channel, stopped_hash);
-- A number that answered STOP gets nothing more, no code either, until a START comes from it: only whoever holds the
-- phone can send one. It belongs to the number and to no company, so it has no company column.
CREATE TABLE channels.opt_out (
  channel text NOT NULL,
  address_hash text NOT NULL,
  at double precision NOT NULL,
  PRIMARY KEY (channel, address_hash)
);
CREATE TABLE channels.opt_in (
  opt_in_id text PRIMARY KEY,
  tenant_id text NOT NULL,
  user_id text NOT NULL,
  channel text NOT NULL,
  text_version text NOT NULL,
  language text NOT NULL,
  created_at double precision NOT NULL,
  address_sealed bytea,
  address_hash text,
  code_hash text,
  coded_at double precision,
  code_until double precision,
  tries integer NOT NULL DEFAULT 0,  -- wrong ones
  last_wrong text,  -- the call that tried last, so that its repeat is not a second try
  consent_id text,
  closed_at double precision
);
CREATE INDEX opt_in_person ON channels.opt_in (tenant_id, user_id, coded_at);
CREATE INDEX opt_in_number ON channels.opt_in (address_hash, coded_at);
-- One row per attempt, and at most one of them holds the event. The others are the marks of what was given back.
CREATE TABLE channels.claim (
  tenant_id text NOT NULL,
  event_id text NOT NULL,
  user_id text NOT NULL,
  channel text NOT NULL,
  attempt_id text NOT NULL,
  held boolean NOT NULL,
  at double precision NOT NULL,
  PRIMARY KEY (tenant_id, event_id, user_id, channel, attempt_id)
);
CREATE UNIQUE INDEX claim_one ON channels.claim (tenant_id, event_id, user_id, channel) WHERE held;
CREATE TABLE channels.budget_use (
  tenant_id text NOT NULL,
  period text NOT NULL,
  units bigint NOT NULL DEFAULT 0,
  PRIMARY KEY (tenant_id, period)
);
CREATE TABLE channels.budget_attempt (
  tenant_id text NOT NULL,
  attempt_id text NOT NULL,
  user_id text,  -- whose message it is; NULL only where the release came before the reservation
  period text NOT NULL,
  units bigint NOT NULL,
  extra bigint NOT NULL DEFAULT 0,
  released boolean NOT NULL DEFAULT false,
  PRIMARY KEY (tenant_id, attempt_id)
);
CREATE INDEX budget_person ON channels.budget_attempt (tenant_id, user_id, period);
CREATE TABLE channels.inbox (
  tenant_id text NOT NULL,
  user_id text NOT NULL,
  event_id text NOT NULL,
  kind text NOT NULL,
  count integer NOT NULL,
  created_at double precision NOT NULL,
  opened_at double precision,
  PRIMARY KEY (tenant_id, user_id, event_id)
);
CREATE TABLE channels.link (
  link_hash text PRIMARY KEY,
  tenant_id text NOT NULL,
  user_id text NOT NULL,
  event_id text NOT NULL,
  expires_at double precision NOT NULL,
  used_at double precision,
  used_by text,  -- the call that opened it
  FOREIGN KEY (tenant_id, user_id, event_id) REFERENCES channels.inbox ON DELETE CASCADE
);
CREATE INDEX link_item ON channels.link (tenant_id, user_id, event_id);

DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['tenant_setting', 'consent', 'binding', 'opt_in', 'claim', 'budget_use', 'budget_attempt',
                           'inbox', 'link'] LOOP
    EXECUTE format('ALTER TABLE channels.%I ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY one_company ON channels.%I USING (tenant_id = current_setting('channels.tenant', true)
      OR current_setting('channels.tenant', true) = '*')$p$, t);
  END LOOP;
END $$;

CREATE FUNCTION channels.enter(p_tenant text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF p_tenant IS NULL OR p_tenant !~ '^[A-Za-z0-9_.:-]{1,128}$' THEN RAISE EXCEPTION 'bad company id'; END IF;
  PERFORM set_config('channels.tenant', p_tenant, true);  -- until the end of this transaction
END $$;
CREATE FUNCTION channels.anywhere() RETURNS void LANGUAGE sql AS $$ SELECT set_config('channels.tenant', '*', true) $$;

-- A consent row is evidence: it is added, and revoked once.
CREATE FUNCTION channels.keep_consent() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' OR OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL
     OR to_jsonb(NEW) - 'revoked_at' - 'revoked_by' <> to_jsonb(OLD) - 'revoked_at' - 'revoked_by' THEN
    RAISE EXCEPTION 'a consent row is only added, or revoked once';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER keep_consent BEFORE UPDATE OR DELETE ON channels.consent
  FOR EACH ROW EXECUTE FUNCTION channels.keep_consent();

CREATE FUNCTION channels.region() RETURNS text LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT s.region FROM channels.store s WHERE s.version = 1
$$;
CREATE FUNCTION channels.push_hosts() RETURNS SETOF text LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$ SELECT h.host FROM channels.push_host h $$;
CREATE FUNCTION channels.send_seconds(p_channel text) RETURNS double precision LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$ SELECT l.seconds FROM channels.send_limit l WHERE l.channel = p_channel $$;

CREATE FUNCTION channels.settings_of(p_tenant text, OUT whatsapp_cleared boolean, OUT push_enabled boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  SELECT s.whatsapp_cleared, s.push_enabled INTO whatsapp_cleared, push_enabled
    FROM channels.tenant_setting s WHERE s.tenant_id = p_tenant;
END $$;

CREATE FUNCTION channels.latest_consent(p_tenant text, p_user text, p_channel text, p_purpose text)
RETURNS SETOF channels.consent LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  RETURN QUERY SELECT c.* FROM channels.consent c WHERE c.tenant_id = p_tenant AND c.user_id = p_user
    AND c.channel = p_channel AND c.purpose = p_purpose ORDER BY c.seq DESC LIMIT 1;
END $$;

CREATE FUNCTION channels.binding_of(p_tenant text, p_user text, p_channel text)
RETURNS SETOF channels.binding LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  RETURN QUERY SELECT b.* FROM channels.binding b
    WHERE b.tenant_id = p_tenant AND b.user_id = p_user AND b.channel = p_channel;
END $$;

-- A person keeps their newest p_keep offers that had no code yet; the older ones go.
CREATE FUNCTION channels.opt_in_start(p_tenant text, p_user text, p_id text, p_channel text, p_version text,
    p_language text, p_now double precision, p_keep integer)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  PERFORM pg_advisory_xact_lock(hashtextextended('person ' || p_tenant || ' ' || p_user, 0));  -- as in opt_in_code
  INSERT INTO channels.opt_in (opt_in_id, tenant_id, user_id, channel, text_version, language, created_at)
    VALUES (p_id, p_tenant, p_user, p_channel, p_version, p_language, p_now) ON CONFLICT DO NOTHING;
  DELETE FROM channels.opt_in o WHERE o.code_hash IS NULL AND o.opt_in_id IN (
    SELECT x.opt_in_id FROM channels.opt_in x WHERE x.tenant_id = p_tenant AND x.user_id = p_user
      AND x.channel = p_channel AND x.code_hash IS NULL
    ORDER BY x.opt_in_id = p_id DESC, x.created_at DESC, x.opt_in_id OFFSET p_keep);
END $$;

-- 'ok', 'gone' (not this person's, closed, too old, or it had its one code), 'person_limit' (every try of this person in
-- the last day, whatever became of it), 'stopped' (the number answered STOP) or 'number_limit' (codes that went out to
-- this number, from every company). The last two are a try as well.
CREATE FUNCTION channels.opt_in_code(p_tenant text, p_user text, p_id text, p_sealed bytea, p_hash text, p_code text,
    p_now double precision, p_until double precision, p_oldest double precision, p_per_person integer,
    p_per_number integer)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE r channels.opt_in; v_person bigint; v_number bigint;
BEGIN
  PERFORM channels.enter(p_tenant);
  PERFORM pg_advisory_xact_lock(hashtextextended('person ' || p_tenant || ' ' || p_user, 0));
  SELECT * INTO r FROM channels.opt_in o
    WHERE o.opt_in_id = p_id AND o.tenant_id = p_tenant AND o.user_id = p_user FOR UPDATE;
  IF NOT FOUND OR r.closed_at IS NOT NULL OR r.created_at < p_oldest THEN RETURN 'gone'; END IF;
  IF r.code_hash IS NOT NULL THEN
    RETURN CASE WHEN r.code_hash <> p_code THEN 'gone' WHEN r.address_hash IS NOT NULL THEN 'ok'
                WHEN EXISTS (SELECT FROM channels.opt_out x WHERE x.channel = r.channel AND x.address_hash = p_hash)
                  THEN 'stopped' ELSE 'number_limit' END;
  END IF;
  SELECT count(*) INTO v_person FROM channels.opt_in o
    WHERE o.tenant_id = p_tenant AND o.user_id = p_user AND o.coded_at > p_now - 86400;
  IF v_person >= p_per_person THEN RETURN 'person_limit'; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('number ' || p_hash, 0));  -- also taken by number_stop
  IF EXISTS (SELECT FROM channels.opt_out x WHERE x.channel = r.channel AND x.address_hash = p_hash) THEN
    UPDATE channels.opt_in o SET code_hash = p_code, coded_at = p_now, code_until = 0 WHERE o.opt_in_id = p_id;
    RETURN 'stopped';
  END IF;
  PERFORM channels.anywhere();  -- the owner of a number is spared codes from every company together
  SELECT count(*) INTO v_number FROM channels.opt_in o WHERE o.address_hash = p_hash AND o.coded_at > p_now - 86400;
  PERFORM channels.enter(p_tenant);
  IF v_number >= p_per_number THEN
    UPDATE channels.opt_in o SET code_hash = p_code, coded_at = p_now, code_until = 0 WHERE o.opt_in_id = p_id;
    RETURN 'number_limit';
  END IF;
  UPDATE channels.opt_in o SET address_sealed = p_sealed, address_hash = p_hash, code_hash = p_code, coded_at = p_now,
    code_until = p_until WHERE o.opt_in_id = p_id;
  RETURN 'ok';
END $$;

-- Whether a code may still go out: asked once more right before it does, so that a STOP or a withdrawal wins.
CREATE FUNCTION channels.opt_in_open(p_tenant text, p_user text, p_id text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  RETURN EXISTS (SELECT FROM channels.opt_in o WHERE o.opt_in_id = p_id AND o.tenant_id = p_tenant
    AND o.user_id = p_user AND o.closed_at IS NULL AND o.address_sealed IS NOT NULL);
END $$;

-- The code was not sent after all: it closes. It still counts for the person who asked, so that nobody can make the
-- provider try without end. For the number it counts only when somebody entered a code meanwhile.
CREATE FUNCTION channels.opt_in_unsent(p_tenant text, p_user text, p_id text, p_now double precision)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  UPDATE channels.opt_in o SET address_hash = NULL WHERE o.opt_in_id = p_id
    AND o.tenant_id = p_tenant AND o.user_id = p_user AND o.tries = 0 AND o.consent_id IS NULL;
  UPDATE channels.opt_in o SET closed_at = coalesce(o.closed_at, p_now), address_sealed = NULL
    WHERE o.opt_in_id = p_id AND o.tenant_id = p_tenant AND o.user_id = p_user;
END $$;

-- The right code writes the consent and the link together, once. 'ok', 'wrong', 'taken' (another person's link has
-- this number; that is no try) or 'gone' (nothing to confirm: closed, no code, too late, or too many tries).
-- p_consent names the call, and the consent if the call writes one.
CREATE FUNCTION channels.opt_in_confirm(p_tenant text, p_user text, p_id text, p_code text, p_consent text,
    p_purpose text, p_member_version bigint, p_roles text[], p_now double precision, p_tries integer)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE r channels.opt_in;
BEGIN
  PERFORM channels.enter(p_tenant);
  SELECT * INTO r FROM channels.opt_in o
    WHERE o.opt_in_id = p_id AND o.tenant_id = p_tenant AND o.user_id = p_user FOR UPDATE;
  IF NOT FOUND THEN RETURN 'gone'; END IF;
  IF r.consent_id = p_consent THEN RETURN 'ok'; END IF;  -- this call again, after its answer was lost
  IF r.last_wrong = p_consent THEN RETURN 'wrong'; END IF;
  IF r.closed_at IS NOT NULL OR r.code_hash IS NULL OR r.code_until <= p_now OR r.tries >= p_tries THEN
    RETURN 'gone';
  END IF;
  IF r.code_hash <> p_code THEN
    UPDATE channels.opt_in o SET tries = o.tries + 1, last_wrong = p_consent WHERE o.opt_in_id = p_id;
    RETURN 'wrong';
  END IF;
  BEGIN
    INSERT INTO channels.consent (consent_id, tenant_id, user_id, channel, purpose, granted_at, granted_by, text_version,
        language)
      VALUES (p_consent, p_tenant, p_user, r.channel, p_purpose, p_now, p_user, r.text_version, r.language);
    INSERT INTO channels.binding AS b (tenant_id, user_id, channel, consent_id, member_version, roles, verified_at,
        address_sealed, address_hash)
      VALUES (p_tenant, p_user, r.channel, p_consent, p_member_version, p_roles, p_now, r.address_sealed,
        r.address_hash)
      ON CONFLICT (tenant_id, user_id, channel) DO UPDATE SET consent_id = excluded.consent_id,
        member_version = excluded.member_version, roles = excluded.roles, verified_at = excluded.verified_at,
        address_sealed = excluded.address_sealed, address_hash = excluded.address_hash, stopped_hash = NULL,
        ended_at = NULL, end_reason = NULL;
  EXCEPTION WHEN unique_violation THEN RETURN 'taken';
  END;
  PERFORM channels.anywhere();  -- a STOP sent from this number until now was not about this link, nor about its person
  UPDATE channels.binding b SET stopped_hash = NULL WHERE b.channel = r.channel AND b.stopped_hash = r.address_hash;
  PERFORM channels.enter(p_tenant);
  UPDATE channels.opt_in o SET consent_id = p_consent, closed_at = p_now, address_sealed = NULL WHERE o.opt_in_id = p_id;
  RETURN 'ok';
END $$;

-- Who has the number of this person's own open opt-in: for the service only, to end the link of someone who left.
CREATE FUNCTION channels.number_holder(p_tenant text, p_user text, p_id text)
RETURNS TABLE (tenant_id text, user_id text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE r channels.opt_in;
BEGIN
  PERFORM channels.enter(p_tenant);
  SELECT * INTO r FROM channels.opt_in o WHERE o.opt_in_id = p_id AND o.tenant_id = p_tenant AND o.user_id = p_user
    AND o.closed_at IS NULL;
  PERFORM channels.anywhere();
  RETURN QUERY SELECT b.tenant_id, b.user_id FROM channels.binding b
    WHERE b.channel = r.channel AND b.address_hash = r.address_hash;
END $$;

-- Withdrawal, a lost role, or the end of a membership when p_channel is NULL: that also empties the inbox. The open
-- opt-ins go first: a confirm that is running holds its row, so this waits for it and then ends what it wrote. An opt-in
-- keeps the hash of its number until `sweep`, because the codes of a number are counted for a day.
CREATE FUNCTION channels.close_links(p_tenant text, p_user text, p_channel text, p_reason text, p_now double precision)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  UPDATE channels.opt_in o SET closed_at = p_now, address_sealed = NULL WHERE o.tenant_id = p_tenant
    AND o.user_id = p_user AND o.channel = coalesce(p_channel, o.channel) AND o.closed_at IS NULL;
  UPDATE channels.binding b SET address_sealed = NULL, address_hash = NULL, ended_at = p_now, end_reason = p_reason
    WHERE b.tenant_id = p_tenant AND b.user_id = p_user AND b.channel = coalesce(p_channel, b.channel)
    AND b.ended_at IS NULL;  -- the link before the consent, as in number_stop, so that the two never block each other
  UPDATE channels.consent c SET revoked_at = p_now, revoked_by = p_reason WHERE c.tenant_id = p_tenant
    AND c.user_id = p_user AND c.channel = coalesce(p_channel, c.channel) AND c.revoked_at IS NULL;
  IF p_channel IS NULL THEN
    UPDATE channels.binding b SET stopped_hash = NULL WHERE b.tenant_id = p_tenant AND b.user_id = p_user;
    DELETE FROM channels.inbox i WHERE i.tenant_id = p_tenant AND i.user_id = p_user;  -- and its links
  END IF;
END $$;

-- STOP from a number: no further code to it, and every link and open opt-in it has ends, in whatever company. Answers
-- whose link this STOP ended, also when it is repeated after a lost answer or sent again. Once somebody linked the number
-- anew, it names no earlier holder.
CREATE FUNCTION channels.number_stop(p_channel text, p_hash text, p_now double precision)
RETURNS TABLE (tenant_id text, user_id text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.anywhere();
  PERFORM pg_advisory_xact_lock(hashtextextended('number ' || p_hash, 0));
  INSERT INTO channels.opt_out AS x VALUES (p_channel, p_hash, p_now)
    ON CONFLICT ON CONSTRAINT opt_out_pkey DO UPDATE SET at = greatest(x.at, excluded.at);
  UPDATE channels.opt_in o SET closed_at = p_now, address_sealed = NULL
    WHERE o.channel = p_channel AND o.address_hash = p_hash AND o.closed_at IS NULL;
  RETURN QUERY WITH ended AS (
      UPDATE channels.binding b SET address_sealed = NULL, address_hash = NULL, ended_at = p_now, end_reason = 'stop',
        stopped_hash = p_hash WHERE b.channel = p_channel AND b.address_hash = p_hash RETURNING b.tenant_id, b.user_id),
    revoked AS (
      UPDATE channels.consent c SET revoked_at = p_now, revoked_by = 'stop' FROM ended e
      WHERE c.tenant_id = e.tenant_id AND c.user_id = e.user_id AND c.channel = p_channel AND c.revoked_at IS NULL)
    SELECT e.tenant_id, e.user_id FROM ended e;
  IF NOT FOUND THEN
    RETURN QUERY SELECT b.tenant_id, b.user_id FROM channels.binding b
      WHERE b.channel = p_channel AND b.stopped_hash = p_hash;
  END IF;
END $$;

-- START from a number, sent at p_sent: codes may go to it again. It lifts only a STOP that was here before it was sent,
-- so a START that is delivered again never undoes a later STOP.
CREATE FUNCTION channels.number_start(p_channel text, p_hash text, p_sent double precision)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('number ' || p_hash, 0));
  DELETE FROM channels.opt_out x WHERE x.channel = p_channel AND x.address_hash = p_hash AND x.at < p_sent;
END $$;

-- A claim belongs to one attempt. Giving it back leaves the mark of that attempt, whatever others do with the event, so
-- that a claim of the same attempt that was cut off and lands late holds nothing.
CREATE FUNCTION channels.claim_event(p_tenant text, p_event text, p_user text, p_channel text, p_attempt text,
    p_now double precision)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  INSERT INTO channels.claim VALUES (p_tenant, p_event, p_user, p_channel, p_attempt, true, p_now)
    ON CONFLICT DO NOTHING;  -- another attempt holds it, or this one has a row already: held, or given back
  RETURN EXISTS (SELECT FROM channels.claim c WHERE c.tenant_id = p_tenant AND c.event_id = p_event
    AND c.user_id = p_user AND c.channel = p_channel AND c.held AND c.attempt_id = p_attempt);
END $$;
CREATE FUNCTION channels.release_claim(p_tenant text, p_event text, p_user text, p_channel text, p_attempt text,
    p_now double precision)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  INSERT INTO channels.claim AS c VALUES (p_tenant, p_event, p_user, p_channel, p_attempt, false, p_now)
    ON CONFLICT (tenant_id, event_id, user_id, channel, attempt_id) DO UPDATE SET held = false, at = excluded.at
      WHERE c.held;
END $$;
CREATE FUNCTION channels.is_claimed(p_tenant text, p_event text, p_user text, p_channel text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  RETURN EXISTS (SELECT FROM channels.claim c WHERE c.tenant_id = p_tenant AND c.event_id = p_event
    AND c.user_id = p_user AND c.channel = p_channel AND c.held);
END $$;

-- Units of one company in one month, and in it of one person, whose share is p_percent of the company's budget and at
-- least one unit. 'ok', 'full' (the company's budget, or a reservation that was given back) or 'person' (their share). The
-- row of the month is locked first, so two sends at an edge cannot both fit.
CREATE FUNCTION channels.budget_reserve(p_tenant text, p_attempt text, p_units bigint, p_period text, p_user text,
    p_percent integer)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_used bigint; v_mine bigint; v_cap bigint; v_released boolean;
BEGIN
  PERFORM channels.enter(p_tenant);
  IF p_user IS NULL OR p_units IS NULL OR p_units < 1 THEN RAISE EXCEPTION 'bad reservation'; END IF;
  INSERT INTO channels.budget_use (tenant_id, period) VALUES (p_tenant, p_period) ON CONFLICT DO NOTHING;
  SELECT u.units INTO v_used FROM channels.budget_use u WHERE u.tenant_id = p_tenant AND u.period = p_period FOR UPDATE;
  SELECT a.released INTO v_released FROM channels.budget_attempt a
    WHERE a.tenant_id = p_tenant AND a.attempt_id = p_attempt;
  IF FOUND THEN RETURN CASE WHEN v_released THEN 'full' ELSE 'ok' END; END IF;
  SELECT s.whatsapp_units INTO v_cap FROM channels.tenant_setting s WHERE s.tenant_id = p_tenant;
  IF v_cap IS NULL OR v_used + p_units > v_cap THEN RETURN 'full'; END IF;
  SELECT coalesce(sum(a.units + a.extra), 0) INTO v_mine FROM channels.budget_attempt a
    WHERE a.tenant_id = p_tenant AND a.user_id = p_user AND a.period = p_period AND NOT a.released;
  IF v_mine + p_units > greatest(1, v_cap * p_percent / 100) THEN RETURN 'person'; END IF;
  INSERT INTO channels.budget_attempt (tenant_id, attempt_id, user_id, period, units)
    VALUES (p_tenant, p_attempt, p_user, p_period, p_units);
  UPDATE channels.budget_use u SET units = u.units + p_units WHERE u.tenant_id = p_tenant AND u.period = p_period;
  RETURN 'ok';
END $$;
-- What the message cost above its reservation, in the month of the reservation and without a limit: it is out.
CREATE FUNCTION channels.budget_charge(p_tenant text, p_attempt text, p_units bigint)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE a channels.budget_attempt;
BEGIN
  PERFORM channels.enter(p_tenant);
  IF p_units IS NULL OR p_units < 1 THEN RAISE EXCEPTION 'bad units'; END IF;
  SELECT * INTO a FROM channels.budget_attempt x WHERE x.tenant_id = p_tenant AND x.attempt_id = p_attempt FOR UPDATE;
  IF NOT FOUND OR a.released OR a.extra NOT IN (0, p_units) THEN RAISE EXCEPTION 'no such reservation'; END IF;
  IF a.extra = 0 THEN
    UPDATE channels.budget_attempt x SET extra = p_units WHERE x.tenant_id = p_tenant AND x.attempt_id = p_attempt;
    UPDATE channels.budget_use u SET units = u.units + p_units WHERE u.tenant_id = p_tenant AND u.period = a.period;
  END IF;
END $$;
-- Leaves a mark like release_claim, so that a reservation that lands late reserves nothing.
CREATE FUNCTION channels.budget_release(p_tenant text, p_attempt text, p_period text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE a channels.budget_attempt;
BEGIN
  PERFORM channels.enter(p_tenant);
  INSERT INTO channels.budget_attempt (tenant_id, attempt_id, period, units, released)
    VALUES (p_tenant, p_attempt, p_period, 0, true) ON CONFLICT DO NOTHING;
  UPDATE channels.budget_attempt x SET released = true
    WHERE x.tenant_id = p_tenant AND x.attempt_id = p_attempt AND NOT x.released RETURNING * INTO a;
  IF FOUND THEN
    UPDATE channels.budget_use u SET units = u.units - a.units WHERE u.tenant_id = p_tenant AND u.period = a.period;
  END IF;
END $$;

CREATE FUNCTION channels.inbox_put(p_tenant text, p_user text, p_event text, p_kind text, p_count integer, p_link text,
    p_now double precision, p_until double precision)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  INSERT INTO channels.inbox VALUES (p_tenant, p_user, p_event, p_kind, p_count, p_now) ON CONFLICT DO NOTHING;
  INSERT INTO channels.link VALUES (p_link, p_tenant, p_user, p_event, p_until) ON CONFLICT DO NOTHING;
END $$;
-- No message with this link is out: it goes, so that a repeated event does not add one each time.
CREATE FUNCTION channels.inbox_unlink(p_tenant text, p_user text, p_link text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  DELETE FROM channels.link l WHERE l.link_hash = p_link AND l.tenant_id = p_tenant AND l.user_id = p_user
    AND l.used_at IS NULL;
END $$;
CREATE FUNCTION channels.inbox_items(p_tenant text, p_user text, p_limit integer)
RETURNS SETOF channels.inbox LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM channels.enter(p_tenant);
  RETURN QUERY SELECT i.* FROM channels.inbox i WHERE i.tenant_id = p_tenant AND i.user_id = p_user
    ORDER BY i.created_at DESC, i.event_id LIMIT p_limit;
END $$;
-- 'unknown' says the same for a link that does not exist and for somebody else's, and leaves theirs unused.
-- p_call names the call, so that its repeat gets the item again and any other call finds the link used.
CREATE FUNCTION channels.link_open(p_tenant text, p_user text, p_link text, p_call text, p_now double precision,
    OUT status text, OUT item channels.inbox)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE l channels.link;
BEGIN
  PERFORM channels.enter(p_tenant);
  SELECT * INTO l FROM channels.link x WHERE x.link_hash = p_link AND x.tenant_id = p_tenant AND x.user_id = p_user
    FOR UPDATE;
  status := CASE WHEN NOT FOUND THEN 'unknown' WHEN l.used_by = p_call THEN 'ok' WHEN l.used_at IS NOT NULL THEN 'used'
                 WHEN l.expires_at <= p_now THEN 'expired' ELSE 'ok' END;
  IF status = 'ok' THEN
    UPDATE channels.link x SET used_at = coalesce(x.used_at, p_now), used_by = p_call WHERE x.link_hash = p_link;
    UPDATE channels.inbox i SET opened_at = coalesce(i.opened_at, p_now) WHERE i.tenant_id = p_tenant
      AND i.user_id = p_user AND i.event_id = l.event_id RETURNING i.* INTO item;
  END IF;
END $$;

-- Housekeeping, run on a schedule. Ends links past their age, with their consent, which frees their numbers; wipes the
-- hash that a STOP left at its link after the same time; removes opt-ins older than the day their codes count for, marks
-- of claims that were given back as long ago, and inbox links that ended. An `opt_out` stays until a START. No age may be under a day. Answers whose links it ended, also
-- when the same call is repeated.
CREATE FUNCTION channels.sweep(p_now double precision, p_opt_ins_before double precision,
    p_links_before double precision, p_live_since double precision)
RETURNS TABLE (tenant_id text, user_id text, channel text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF (p_now < 'infinity' AND greatest(p_opt_ins_before, p_links_before, p_live_since) <= p_now - 86400
      AND num_nulls(p_opt_ins_before, p_links_before, p_live_since) = 0) IS NOT TRUE THEN  -- nan counts as the greatest
    RAISE EXCEPTION 'an age under a day';
  END IF;
  PERFORM channels.anywhere();
  DELETE FROM channels.opt_in o WHERE greatest(o.created_at, o.coded_at) < p_opt_ins_before;
  DELETE FROM channels.claim c WHERE NOT c.held AND c.at < p_opt_ins_before;
  DELETE FROM channels.link l WHERE l.expires_at < p_links_before;
  UPDATE channels.binding b SET address_sealed = NULL, address_hash = NULL, ended_at = p_now, end_reason = 'expired'
    WHERE b.ended_at IS NULL AND b.verified_at < p_live_since;
  UPDATE channels.consent c SET revoked_at = p_now, revoked_by = 'expired' FROM channels.binding b
    WHERE b.end_reason = 'expired' AND b.ended_at = p_now AND c.tenant_id = b.tenant_id AND c.user_id = b.user_id
    AND c.channel = b.channel AND c.revoked_at IS NULL;
  UPDATE channels.binding b SET stopped_hash = NULL WHERE b.stopped_hash IS NOT NULL AND b.ended_at < p_live_since;
  RETURN QUERY SELECT b.tenant_id, b.user_id, b.channel FROM channels.binding b
    WHERE b.end_reason = 'expired' AND b.ended_at = p_now;
END $$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA channels FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE channels_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;  -- for later migrations
GRANT USAGE ON SCHEMA channels TO channels_runtime;
GRANT EXECUTE ON FUNCTION channels.region, channels.push_hosts, channels.send_seconds, channels.settings_of,
  channels.latest_consent, channels.binding_of, channels.opt_in_start, channels.opt_in_code, channels.opt_in_open,
  channels.opt_in_unsent, channels.opt_in_confirm, channels.number_holder, channels.close_links, channels.number_stop,
  channels.number_start, channels.claim_event,
  channels.release_claim, channels.is_claimed, channels.budget_reserve, channels.budget_charge,
  channels.budget_release, channels.inbox_put, channels.inbox_unlink, channels.inbox_items, channels.link_open,
  channels.sweep TO channels_runtime;
COMMIT;
