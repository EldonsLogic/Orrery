-- WEB-061: the store behind the public links (pay, unsubscribe, accept, storefront). Run once per region database by
-- its owner, stopping at the first error (psql -v ON_ERROR_STOP=1), then stamp the region:
--   INSERT INTO gateway_public.store_region (region) VALUES ('<region>');
-- All access is through the functions below. They run as the no-login owner role. Two roles may call them, neither has
-- a right on any table: gateway_public_runtime (the public pages' calls) and gateway_public_issuer (the company side:
-- makes and withdraws links, publishes texts, reads its own records). The public side cannot make or withdraw a link.
-- The company comes only from the stored link: no public function takes one. Every function writes its audit row in the
-- transaction of its effect, so no row means no effect; only the company side's two reads (acceptances_of and
-- opted_out_at) write none. Every call on a ref locks the link first, then the document.
-- Time is this database's clock, read after that lock. The checkouts of pay links come with a later migration.
--
-- Logins, one of each per region database, with passwords from the secret store. The store refuses a pages login that
-- can do more than this:
--   CREATE ROLE <pages login> LOGIN PASSWORD '...' IN ROLE gateway_public_runtime;
--   CREATE ROLE <company login> LOGIN PASSWORD '...' IN ROLE gateway_public_issuer;
--   GRANT CONNECT ON DATABASE <database> TO <pages login>, <company login>;
-- This run closes the database to every login that is not named so (CONNECT is taken from PUBLIC). The roles are shared
-- by all databases of a server, so one and the same owner migrates every region on it.
-- A failed run changes nothing, and neither does a second one: it stops at the schema that exists.
-- To take it out again, as the same owner. This deletes every record, so export audit, acceptance, opt_out and
-- document_revision first. How one contact or one company is removed is in ADR-0190.
--   GRANT <pages login>, <company login>, gateway_public_runtime, gateway_public_issuer TO CURRENT_USER;
--   DROP SCHEMA gateway_public CASCADE;
--   DROP OWNED BY <pages login>, <company login>, gateway_public_owner, gateway_public_runtime, gateway_public_issuer;
--   GRANT CONNECT ON DATABASE <database> TO PUBLIC;  -- only if it was open to every login before
--   DROP ROLE <pages login>, <company login>;
--   DROP ROLE gateway_public_owner, gateway_public_runtime, gateway_public_issuer;  -- after the cluster's last region
BEGIN;
DO $$ DECLARE r text; BEGIN
  FOREACH r IN ARRAY ARRAY['gateway_public_owner', 'gateway_public_runtime', 'gateway_public_issuer'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r) THEN EXECUTE format('CREATE ROLE %I NOLOGIN', r); END IF;
  END LOOP;
  -- Roles are shared by every database of a cluster, so a login is let into its own region's database by name.
  EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', current_database());
  IF has_database_privilege('public', current_database(), 'CONNECT') THEN  -- only a warning if not the database owner
    RAISE EXCEPTION 'run this as the owner of the database';
  END IF;
END $$;
GRANT gateway_public_owner TO CURRENT_USER;
CREATE SCHEMA gateway_public AUTHORIZATION gateway_public_owner;
SET LOCAL ROLE gateway_public_owner;

CREATE TABLE gateway_public.store_region (
  one boolean PRIMARY KEY DEFAULT true CHECK (one),
  region text NOT NULL CHECK (region <> '')
);
CREATE TABLE gateway_public.link (
  ref text PRIMARY KEY CHECK (ref ~ '^[A-Za-z0-9_-]{8,64}$'),
  tenant_id text NOT NULL CHECK (tenant_id ~ '^[A-Za-z0-9_]{1,64}$' AND tenant_id <> 'platform'),
  kind text NOT NULL CHECK (kind IN ('pay', 'unsubscribe', 'accept')),
  target_id text NOT NULL CHECK (target_id ~ '^[A-Za-z0-9_-]{1,64}$'),  -- the invoice, contact or document
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
  revoked_at timestamptz,
  UNIQUE (ref, tenant_id, target_id)  -- the records below point at all three, so none can name another company
);
-- The link numbers (nonces) that were issued, as SHA-256. A call with any other number is refused (ADR-0189, choice b),
-- and a record of it cannot be written. `issue_link` makes one per ref; the port contract allows more.
CREATE TABLE gateway_public.issued (
  ref text NOT NULL REFERENCES gateway_public.link,
  nonce_hash bytea NOT NULL CHECK (octet_length(nonce_hash) = 32),
  PRIMARY KEY (ref, nonce_hash)
);
-- A changed text is a new version; a version is never edited. `document` names the current one.
CREATE TABLE gateway_public.document_revision (
  tenant_id text NOT NULL CHECK (tenant_id ~ '^[A-Za-z0-9_]{1,64}$' AND tenant_id <> 'platform'),
  document_id text NOT NULL CHECK (document_id ~ '^[A-Za-z0-9_-]{1,64}$'),
  version text NOT NULL,
  title text NOT NULL,
  published_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, document_id, version)
);
CREATE TABLE gateway_public.document (
  tenant_id text NOT NULL,
  document_id text NOT NULL,
  version text NOT NULL,
  PRIMARY KEY (tenant_id, document_id),
  FOREIGN KEY (tenant_id, document_id, version) REFERENCES gateway_public.document_revision
);
-- One row per acceptance (Q-844: a new link for the same document may be accepted again). `starts` is true on the first
-- one of a document version only, whatever link it came by: what an acceptance starts is started from that row, so it
-- runs once.
CREATE TABLE gateway_public.acceptance (
  ref text NOT NULL,
  nonce_hash bytea NOT NULL,
  tenant_id text NOT NULL,
  document_id text NOT NULL,
  version text NOT NULL,
  locale text NOT NULL CHECK (locale IN ('ar', 'en')),
  -- The key that signed the link (ADR-0119); null only from the conformance suite.
  link_kid text CHECK (link_kid ~ '^[A-Za-z0-9_-]{1,16}$'),
  page_at timestamptz NOT NULL,  -- the page's clock, as given
  at timestamptz NOT NULL,
  starts boolean NOT NULL,
  PRIMARY KEY (ref, nonce_hash),
  FOREIGN KEY (ref, nonce_hash) REFERENCES gateway_public.issued,
  FOREIGN KEY (ref, tenant_id, document_id) REFERENCES gateway_public.link (ref, tenant_id, target_id),
  FOREIGN KEY (tenant_id, document_id, version) REFERENCES gateway_public.document_revision
);
CREATE UNIQUE INDEX acceptance_starts_once ON gateway_public.acceptance (tenant_id, document_id, version)
  WHERE starts;
CREATE INDEX acceptance_of_document ON gateway_public.acceptance (tenant_id, document_id);
-- One row per unsubscribe link used. A repeat moves last_at, so a click after a later opt-in still counts.
CREATE TABLE gateway_public.opt_out (
  ref text NOT NULL,
  nonce_hash bytea NOT NULL,
  tenant_id text NOT NULL,
  contact_id text NOT NULL,
  first_at timestamptz NOT NULL,
  last_at timestamptz NOT NULL,
  PRIMARY KEY (ref, nonce_hash),
  FOREIGN KEY (ref, nonce_hash) REFERENCES gateway_public.issued,
  FOREIGN KEY (ref, tenant_id, contact_id) REFERENCES gateway_public.link (ref, tenant_id, target_id)
);
CREATE INDEX opt_out_of_contact ON gateway_public.opt_out (tenant_id, contact_id, last_at);
CREATE TABLE gateway_public.storefront (
  slug text PRIMARY KEY CHECK (slug ~ '^[a-z0-9-]{1,48}$'),
  tenant_id text NOT NULL CHECK (tenant_id ~ '^[A-Za-z0-9_]{1,64}$' AND tenant_id <> 'platform'),
  live boolean NOT NULL  -- a slug taken down stays with its company
);
CREATE TABLE gateway_public.seen_request (
  request_id text PRIMARY KEY CHECK (request_id ~ '^[A-Za-z0-9_-]{22}$'),
  key_id text NOT NULL CHECK (key_id ~ '^[A-Za-z0-9_-]{1,16}$'),
  seen_at timestamptz NOT NULL,
  used_for text  -- the operation and the link or shop address it served; null until then
);
CREATE INDEX seen_request_age ON gateway_public.seen_request (seen_at);
CREATE TABLE gateway_public.audit (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  at timestamptz NOT NULL DEFAULT clock_timestamp(),
  -- These rows cannot be deleted, so nothing of any length or in free words gets in. A new word comes with the
  -- migration that uses it.
  action text NOT NULL CHECK (action IN ('claim', 'unsubscribe', 'accept-document', 'accept', 'storefront', 'other',
    'issue-link', 'revoke-link', 'publish-document', 'set-storefront')),
  status text NOT NULL CHECK (status IN ('ok', 'used', 'unknown', 'stale', 'refused')),  -- what was answered
  reason text CHECK (reason IN ('no_link', 'other_kind', 'revoked', 'expired', 'not_issued', 'no_document', 'replayed',
    'bad_request')),  -- why; kept here and never answered
  request_id text,       -- a signed call of the public pages, with the key that signed it
  key_id text,
  actor text CHECK (length(actor) BETWEEN 1 AND 200),  -- or a verified person or service of the company side
  tenant_id text CHECK (tenant_id ~ '^[A-Za-z0-9_]{1,64}$'),
  ref text CHECK (ref ~ '^[A-Za-z0-9_-]{8,64}$'),
  nonce_hash bytea CHECK (octet_length(nonce_hash) = 32),
  subject text CHECK (subject ~ '^[A-Za-z0-9_-]{1,64}$'),  -- the document or shop address, where no link names it
  version text CHECK (length(version) <= 128),  -- of a published text
  live boolean,  -- a shop address: put up or taken down
  CHECK (num_nonnulls(request_id, actor) = 1 AND num_nonnulls(request_id, key_id) IN (0, 2))
);
CREATE INDEX audit_of_tenant ON gateway_public.audit (tenant_id, id);

CREATE FUNCTION gateway_public.only_added() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION 'rows of % are only added', TG_TABLE_NAME; END $$;
CREATE TRIGGER only_added BEFORE UPDATE OR DELETE OR TRUNCATE ON gateway_public.audit
  FOR EACH STATEMENT EXECUTE FUNCTION gateway_public.only_added();
CREATE TRIGGER only_added BEFORE UPDATE OR DELETE OR TRUNCATE ON gateway_public.acceptance
  FOR EACH STATEMENT EXECUTE FUNCTION gateway_public.only_added();
CREATE TRIGGER only_added BEFORE UPDATE OR DELETE OR TRUNCATE ON gateway_public.document_revision
  FOR EACH STATEMENT EXECUTE FUNCTION gateway_public.only_added();

-- Helpers. No role but the owner may call them.
CREATE FUNCTION gateway_public.check_region(p_region text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT FROM gateway_public.store_region r WHERE r.region = p_region) THEN
    RAISE EXCEPTION 'public link store belongs to another region';
  END IF;
END $$;

-- A request id must have been claimed first and serves one operation on one link or shop address. Whether the claim was
-- the first one only claim_request can tell: its caller must stop at `false`.
CREATE FUNCTION gateway_public.note_request(p_request_id text, p_action text, p_status text, p_reason text,
    p_tenant text, p_ref text, p_nonce_hash bytea, p_subject text DEFAULT NULL) RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_key text; v_use text := concat_ws(' ', p_action, p_ref, p_subject);
BEGIN
  UPDATE gateway_public.seen_request s SET used_for = v_use
    WHERE s.request_id = p_request_id AND coalesce(s.used_for, v_use) = v_use RETURNING s.key_id INTO v_key;
  IF NOT FOUND THEN RAISE EXCEPTION 'request id was not claimed, or served another call'; END IF;
  INSERT INTO gateway_public.audit (action, status, reason, request_id, key_id, tenant_id, ref, nonce_hash, subject)
    VALUES (p_action, p_status, p_reason, p_request_id, v_key, p_tenant, p_ref, p_nonce_hash, p_subject);
END $$;

CREATE FUNCTION gateway_public.note_actor(p_actor text, p_action text, p_status text, p_tenant text, p_ref text,
    p_subject text DEFAULT NULL, p_version text DEFAULT NULL, p_live boolean DEFAULT NULL)
RETURNS void LANGUAGE sql AS $$
  INSERT INTO gateway_public.audit (action, status, actor, tenant_id, ref, subject, version, live)
    VALUES (p_action, p_status, p_actor, p_tenant, p_ref, p_subject, p_version, p_live)
$$;

-- Locks the link until the end of the transaction. `reason` is null for a live link of this kind with a number that was
-- issued for it. A missing number is one that was not issued.
CREATE FUNCTION gateway_public.find_link(p_ref text, p_kind text, p_nonce_hash bytea, OUT tenant_id text,
    OUT target_id text, OUT reason text, OUT at timestamptz) LANGUAGE plpgsql AS $$
DECLARE l gateway_public.link;
BEGIN
  SELECT * INTO l FROM gateway_public.link x WHERE x.ref = p_ref FOR UPDATE;
  at := clock_timestamp();
  tenant_id := l.tenant_id;
  target_id := l.target_id;
  reason := CASE WHEN l.ref IS NULL THEN 'no_link' WHEN l.kind <> p_kind THEN 'other_kind'
                 WHEN l.revoked_at IS NOT NULL THEN 'revoked' WHEN l.expires_at <= at THEN 'expired'
                 WHEN NOT EXISTS (SELECT FROM gateway_public.issued i WHERE i.ref = p_ref
                                  AND i.nonce_hash = p_nonce_hash) THEN 'not_issued' END;
END $$;

-- The page counts UTF-16 units: a character outside the basic plane (four bytes in UTF-8) is two.
CREATE FUNCTION gateway_public.utf16_units(p text) RETURNS bigint LANGUAGE sql IMMUTABLE AS $$
  SELECT coalesce(sum(CASE WHEN octet_length(c) = 4 THEN 2 ELSE 1 END), 0) FROM string_to_table(p, NULL) AS c
$$;

-- For the public pages (gateway_public_runtime) --

-- True once per request id; at `false` the caller must refuse the call. Kept ten minutes; a signed time is good for 60
-- seconds either way.
CREATE FUNCTION gateway_public.claim_request(p_region text, p_request_id text, p_key_id text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM gateway_public.check_region(p_region);
  DELETE FROM gateway_public.seen_request d WHERE d.request_id IN (
    SELECT x.request_id FROM gateway_public.seen_request x WHERE x.seen_at < clock_timestamp() - interval '10 minutes'
    ORDER BY x.seen_at LIMIT 10 FOR UPDATE SKIP LOCKED);
  INSERT INTO gateway_public.seen_request VALUES (p_request_id, p_key_id, clock_timestamp()) ON CONFLICT DO NOTHING;
  IF FOUND THEN RETURN true; END IF;
  INSERT INTO gateway_public.audit (action, status, reason, request_id, key_id)
    VALUES ('claim', 'refused', 'replayed', p_request_id, p_key_id);
  RETURN false;
END $$;

-- The caller refused the request itself, for example for its shape. The table takes only the words on its lists, so no
-- text from a request gets in; `other` is for an operation that does not exist.
CREATE FUNCTION gateway_public.note_refusal(p_region text, p_request_id text, p_action text, p_reason text, p_ref text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM gateway_public.check_region(p_region);
  PERFORM gateway_public.note_request(p_request_id, p_action, 'refused', p_reason,
    (SELECT l.tenant_id FROM gateway_public.link l WHERE l.ref = p_ref), p_ref, NULL);
END $$;

CREATE FUNCTION gateway_public.unsubscribe(p_region text, p_request_id text, p_ref text, p_nonce_hash bytea)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE l record; v_status text := 'unknown';
BEGIN
  PERFORM gateway_public.check_region(p_region);
  SELECT * INTO l FROM gateway_public.find_link(p_ref, 'unsubscribe', p_nonce_hash);
  IF l.reason IS NULL THEN
    UPDATE gateway_public.opt_out o SET last_at = l.at WHERE o.ref = p_ref AND o.nonce_hash = p_nonce_hash;
    v_status := CASE WHEN FOUND THEN 'used' ELSE 'ok' END;
    IF v_status = 'ok' THEN
      INSERT INTO gateway_public.opt_out VALUES (p_ref, p_nonce_hash, l.tenant_id, l.target_id, l.at, l.at);
    END IF;
  END IF;
  PERFORM gateway_public.note_request(p_request_id, 'unsubscribe', v_status, l.reason, l.tenant_id, p_ref,
                                      p_nonce_hash);
  RETURN v_status;
END $$;

-- The page sends no link number here, so only the ref is checked.
CREATE FUNCTION gateway_public.accept_document(p_region text, p_request_id text, p_ref text,
    OUT status text, OUT title text, OUT version text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE l record; v_reason text;
BEGIN
  PERFORM gateway_public.check_region(p_region);
  SELECT * INTO l FROM gateway_public.find_link(p_ref, 'accept', NULL);
  v_reason := nullif(l.reason, 'not_issued');
  IF v_reason IS NULL THEN
    SELECT r.title, r.version INTO title, version
      FROM gateway_public.document d JOIN gateway_public.document_revision r USING (tenant_id, document_id, version)
      WHERE d.tenant_id = l.tenant_id AND d.document_id = l.target_id;
    IF NOT FOUND THEN v_reason := 'no_document'; END IF;
  END IF;
  status := CASE WHEN v_reason IS NULL THEN 'ok' ELSE 'unknown' END;
  PERFORM gateway_public.note_request(p_request_id, 'accept-document', status, v_reason, l.tenant_id, p_ref, NULL);
END $$;

-- The link, then a repeat ('used'), then the version ('stale', which does not use the link up), then the record.
CREATE FUNCTION gateway_public.accept(p_region text, p_request_id text, p_ref text, p_nonce_hash bytea,
    p_page_at timestamptz, p_version text, p_locale text, p_link_kid text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE l record; v_reason text; v_status text; v_current text;
BEGIN
  PERFORM gateway_public.check_region(p_region);
  SELECT * INTO l FROM gateway_public.find_link(p_ref, 'accept', p_nonce_hash);
  v_reason := l.reason;
  IF v_reason IS NULL THEN
    -- Held until the end, so a new version waits for this acceptance or is seen by it, and so does an acceptance by
    -- another link: only one of them can be the first.
    SELECT d.version INTO v_current FROM gateway_public.document d
      WHERE d.tenant_id = l.tenant_id AND d.document_id = l.target_id FOR UPDATE;
    IF NOT FOUND THEN v_reason := 'no_document'; END IF;
  END IF;
  IF v_reason IS NOT NULL THEN
    v_status := 'unknown';
  ELSIF EXISTS (SELECT FROM gateway_public.acceptance a WHERE a.ref = p_ref AND a.nonce_hash = p_nonce_hash) THEN
    v_status := 'used';
  ELSIF v_current IS DISTINCT FROM p_version THEN
    v_status := 'stale';
  ELSE
    v_status := 'ok';
    INSERT INTO gateway_public.acceptance (ref, nonce_hash, tenant_id, document_id, version, locale, link_kid, page_at,
        at, starts)
      VALUES (p_ref, p_nonce_hash, l.tenant_id, l.target_id, v_current, p_locale, p_link_kid, p_page_at, l.at,
        NOT EXISTS (SELECT FROM gateway_public.acceptance a WHERE a.tenant_id = l.tenant_id
          AND a.document_id = l.target_id AND a.version = v_current AND a.starts));
  END IF;
  PERFORM gateway_public.note_request(p_request_id, 'accept', v_status, v_reason, l.tenant_id, p_ref, p_nonce_hash);
  RETURN v_status;
END $$;

CREATE FUNCTION gateway_public.storefront_of(p_region text, p_request_id text, p_slug text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_tenant text; v_status text;
BEGIN
  PERFORM gateway_public.check_region(p_region);
  SELECT s.tenant_id INTO v_tenant FROM gateway_public.storefront s WHERE s.slug = p_slug AND s.live;
  v_status := CASE WHEN FOUND THEN 'ok' ELSE 'unknown' END;
  PERFORM gateway_public.note_request(p_request_id, 'storefront', v_status, NULL, v_tenant, NULL, NULL, p_slug);
  RETURN v_status;
END $$;

-- For the company side (gateway_public_issuer). Its caller has verified who asks and for which company --

-- The ref (244 random bits, 43 characters) and the link number (72 random bits, 12 characters) are made here. The
-- number is answered this once and kept only as a hash; whoever signs the link puts both in it.
-- An unsubscribe link takes no `p_expires_at`: it outlives the ten years (3,650 days) of the page's link, because an
-- expired one would show "done" and store no opt-out.
CREATE FUNCTION gateway_public.issue_link(p_region text, p_actor text, p_tenant text, p_kind text, p_target text,
    p_expires_at timestamptz, OUT ref text, OUT nonce text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_now timestamptz := clock_timestamp();
BEGIN
  PERFORM gateway_public.check_region(p_region);
  IF (p_kind = 'unsubscribe') <> (p_expires_at IS NULL) THEN RAISE EXCEPTION 'bad life of a link'; END IF;
  ref := rtrim(translate(encode(uuid_send(gen_random_uuid()) || uuid_send(gen_random_uuid()), 'base64'), '+/', '-_'),
               '=');
  nonce := translate(encode(substring(sha256(uuid_send(gen_random_uuid()) || uuid_send(gen_random_uuid())) FOR 9),
                            'base64'), '+/', '-_');
  INSERT INTO gateway_public.link (ref, tenant_id, kind, target_id, created_at, expires_at)
    VALUES (ref, p_tenant, p_kind, p_target, v_now, coalesce(p_expires_at, v_now + interval '3660 days'));
  INSERT INTO gateway_public.issued VALUES (ref, sha256(convert_to(nonce, 'UTF8')));
  PERFORM gateway_public.note_actor(p_actor, 'issue-link', 'ok', p_tenant, ref);
END $$;

-- False: this company has no such link, or it is an unsubscribe link. That one cannot be withdrawn: the visitor would
-- see "done" and no opt-out would be stored. It waits for a call that holds the link; later ones are refused.
CREATE FUNCTION gateway_public.revoke_link(p_region text, p_actor text, p_tenant text, p_ref text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_kind text; v_status text;
BEGIN
  PERFORM gateway_public.check_region(p_region);
  SELECT l.kind INTO v_kind FROM gateway_public.link l WHERE l.ref = p_ref AND l.tenant_id = p_tenant;
  v_status := CASE WHEN NOT FOUND THEN 'unknown' WHEN v_kind = 'unsubscribe' THEN 'refused' ELSE 'ok' END;
  IF v_status = 'ok' THEN
    UPDATE gateway_public.link l SET revoked_at = coalesce(l.revoked_at, clock_timestamp()) WHERE l.ref = p_ref;
  END IF;
  PERFORM gateway_public.note_actor(p_actor, 'revoke-link', v_status, p_tenant, p_ref);
  RETURN v_status = 'ok';
END $$;

-- A version that exists is refused, also with the same title: a changed text is a new version. Anything the page would
-- answer 503 for is refused here: length, control characters, U+202A to U+202E and U+2066 to U+2069 (they turn the
-- reading direction around), and the replacement character of a damaged text.
CREATE FUNCTION gateway_public.publish_document(p_region text, p_actor text, p_tenant text, p_document text,
    p_version text, p_title text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM gateway_public.check_region(p_region);
  IF (p_version || p_title) ~ '[\u0001-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069\ufffd]'
     OR gateway_public.utf16_units(p_version) NOT BETWEEN 1 AND 128
     OR gateway_public.utf16_units(p_title) NOT BETWEEN 1 AND 300 THEN
    RAISE EXCEPTION 'bad document version or title';
  END IF;
  INSERT INTO gateway_public.document_revision
    VALUES (p_tenant, p_document, p_version, p_title, clock_timestamp());
  INSERT INTO gateway_public.document VALUES (p_tenant, p_document, p_version)
    ON CONFLICT (tenant_id, document_id) DO UPDATE SET version = excluded.version;
  PERFORM gateway_public.note_actor(p_actor, 'publish-document', 'ok', p_tenant, NULL, p_document, p_version);
END $$;

-- False: the slug belongs to another company.
CREATE FUNCTION gateway_public.set_storefront(p_region text, p_actor text, p_tenant text, p_slug text, p_live boolean)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_done boolean;
BEGIN
  PERFORM gateway_public.check_region(p_region);
  INSERT INTO gateway_public.storefront AS s VALUES (p_slug, p_tenant, p_live)
    ON CONFLICT (slug) DO UPDATE SET live = excluded.live WHERE s.tenant_id = excluded.tenant_id;
  v_done := FOUND;
  PERFORM gateway_public.note_actor(p_actor, 'set-storefront', CASE WHEN v_done THEN 'ok' ELSE 'refused' END, p_tenant,
                                    NULL, p_slug, p_live => p_live);
  RETURN v_done;
END $$;

CREATE FUNCTION gateway_public.acceptances_of(p_region text, p_tenant text, p_document text)
RETURNS TABLE (ref text, version text, locale text, link_kid text, page_at timestamptz, at timestamptz, starts boolean)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM gateway_public.check_region(p_region);
  RETURN QUERY SELECT a.ref, a.version, a.locale, a.link_kid, a.page_at, a.at, a.starts
    FROM gateway_public.acceptance a WHERE a.tenant_id = p_tenant AND a.document_id = p_document ORDER BY a.at;
END $$;

-- Null: never opted out by a link. Whoever sends mail compares it with the time of the contact's own yes.
CREATE FUNCTION gateway_public.opted_out_at(p_region text, p_tenant text, p_contact text) RETURNS timestamptz
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM gateway_public.check_region(p_region);
  RETURN (SELECT max(o.last_at) FROM gateway_public.opt_out o
          WHERE o.tenant_id = p_tenant AND o.contact_id = p_contact);
END $$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA gateway_public FROM PUBLIC;
-- The same for functions of later migrations. With IN SCHEMA this would change nothing: it can only add rights.
ALTER DEFAULT PRIVILEGES FOR ROLE gateway_public_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
GRANT USAGE ON SCHEMA gateway_public TO gateway_public_runtime, gateway_public_issuer;
GRANT EXECUTE ON FUNCTION gateway_public.claim_request, gateway_public.note_refusal, gateway_public.unsubscribe,
  gateway_public.accept_document, gateway_public.accept, gateway_public.storefront_of TO gateway_public_runtime;
GRANT EXECUTE ON FUNCTION gateway_public.issue_link, gateway_public.revoke_link, gateway_public.publish_document,
  gateway_public.set_storefront, gateway_public.acceptances_of, gateway_public.opted_out_at TO gateway_public_issuer;
COMMIT;
