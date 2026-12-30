-- WEB-061: the checkouts of pay links. Run after 0001_public_links.sql, the same way.
BEGIN;
SET LOCAL ROLE gateway_public_owner;

-- One row per checkout asked of the payments service, counted per invoice: two links for one invoice share it, or the
-- customer could pay twice. The next one is made only when the last one has expired, or when the payments service has
-- said that it ended it (ports.py). `ref` is the link that asked first.
CREATE TABLE gateway_public.pay_session (
  idempotency_key uuid PRIMARY KEY,
  ref text NOT NULL,
  attempt int NOT NULL,
  tenant_id text NOT NULL,
  invoice_id text NOT NULL,
  checkout_id text CHECK (checkout_id ~ '^[\u0021-\u007e]{1,128}$'),  -- null until the payments service has answered
  expires_at timestamptz,
  ended_at timestamptz,  -- the payments service said so; this is never taken back
  UNIQUE (tenant_id, invoice_id, attempt),
  FOREIGN KEY (ref, tenant_id, invoice_id) REFERENCES gateway_public.link (ref, tenant_id, target_id)
);

-- The words of pay links in the audit, next to the ones of 0001. And who acted is an id like every other one here, so no
-- name, address or sentence gets into a row that cannot be deleted.
ALTER TABLE gateway_public.audit
  DROP CONSTRAINT audit_actor_check, ADD CONSTRAINT audit_actor_check CHECK (actor ~ '^[A-Za-z0-9_-]{1,64}$'),
  DROP CONSTRAINT audit_action_check, DROP CONSTRAINT audit_status_check, DROP CONSTRAINT audit_reason_check,
  ADD CONSTRAINT audit_action_check CHECK (action IN ('claim', 'unsubscribe', 'accept-document', 'accept', 'storefront',
    'other', 'issue-link', 'revoke-link', 'publish-document', 'set-storefront', 'pay-start')),
  ADD CONSTRAINT audit_status_check CHECK (status IN ('ok', 'used', 'unknown', 'stale', 'refused', 'begun', 'pending',
    'expired', 'mismatch')),
  ADD CONSTRAINT audit_reason_check CHECK (reason IN ('no_link', 'other_kind', 'revoked', 'expired', 'not_issued',
    'no_document', 'replayed', 'bad_request', 'payments_unavailable', 'payments_bad_answer', 'payments_other_answer'));

-- As in 0001, and only for the words of the public side: its login writes no row that reads like the company side's.
CREATE OR REPLACE FUNCTION gateway_public.note_refusal(p_region text, p_request_id text, p_action text, p_reason text,
    p_ref text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM gateway_public.check_region(p_region);
  IF p_action IN ('pay-start', 'unsubscribe', 'accept-document', 'accept', 'storefront', 'other') IS NOT TRUE THEN
    RAISE EXCEPTION 'not an operation of the public pages';
  END IF;
  PERFORM gateway_public.note_request(p_request_id, p_action, 'refused', p_reason,
    (SELECT l.tenant_id FROM gateway_public.link l WHERE l.ref = p_ref), p_ref, NULL);
END $$;

-- Before the payments service is asked. The same key until its checkout has expired or was ended, so a repeat gets the
-- same one; `asked_before` says that it is a repeat. The company and invoice go to the gateway, which needs them to ask;
-- the page never gets them.
CREATE FUNCTION gateway_public.pay_begin(p_region text, p_request_id text, p_ref text, p_nonce_hash bytea,
    OUT status text, OUT tenant_id text, OUT invoice_id text, OUT idempotency_key uuid, OUT asked_before boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE l record; s gateway_public.pay_session; v_now timestamptz;
BEGIN
  PERFORM gateway_public.check_region(p_region);
  SELECT * INTO l FROM gateway_public.find_link(p_ref, 'pay', p_nonce_hash);
  status := CASE WHEN l.reason IS NULL THEN 'begun' ELSE 'unknown' END;
  IF status = 'begun' THEN
    tenant_id := l.tenant_id;
    invoice_id := l.target_id;
    -- Links of one invoice take turns from here to the end. Two invoices with the same hash only wait for each other.
    PERFORM pg_advisory_xact_lock(hashtextextended(l.tenant_id || ' ' || l.target_id, 61));
    v_now := clock_timestamp();
    SELECT * INTO s FROM gateway_public.pay_session x WHERE x.tenant_id = l.tenant_id AND x.invoice_id = l.target_id
      ORDER BY x.attempt DESC LIMIT 1;
    idempotency_key := s.idempotency_key;
    asked_before := s.ref IS NOT NULL AND s.ended_at IS NULL AND coalesce(s.expires_at > v_now, true);
    IF NOT asked_before THEN
      idempotency_key := gen_random_uuid();
      INSERT INTO gateway_public.pay_session (idempotency_key, ref, attempt, tenant_id, invoice_id)
        VALUES (idempotency_key, p_ref, coalesce(s.attempt, 0) + 1, l.tenant_id, l.target_id);
    END IF;
  END IF;
  PERFORM gateway_public.note_request(p_request_id, 'pay-start', status, l.reason, l.tenant_id, p_ref, p_nonce_hash);
END $$;

-- After it answered. The link is looked at again: it may have been withdrawn meanwhile. 'expired': this checkout cannot
-- be paid any more, or another one took its place while the answer was on its way; begin once more. 'mismatch': another
-- checkout than this key had before.
CREATE FUNCTION gateway_public.pay_finish(p_region text, p_request_id text, p_ref text, p_nonce_hash bytea, p_key uuid,
    p_state text, p_checkout_id text, p_expires_at timestamptz) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE l record; v_status text;
BEGIN
  PERFORM gateway_public.check_region(p_region);
  SELECT * INTO l FROM gateway_public.find_link(p_ref, 'pay', p_nonce_hash);
  IF l.reason IS NOT NULL THEN
    v_status := 'unknown';
  ELSIF p_state = 'paid' THEN
    v_status := 'used';
  ELSIF p_state = 'pending' THEN
    v_status := 'pending';
  ELSIF p_state = 'ended' THEN
    UPDATE gateway_public.pay_session s SET ended_at = coalesce(s.ended_at, l.at)
      WHERE s.idempotency_key = p_key AND s.tenant_id = l.tenant_id AND s.invoice_id = l.target_id;
    v_status := CASE WHEN FOUND THEN 'expired' ELSE 'mismatch' END;
  ELSIF p_state IS DISTINCT FROM 'open' OR num_nulls(p_checkout_id, p_expires_at) > 0 THEN
    RAISE EXCEPTION 'bad checkout';
  ELSE
    -- The turn of pay_begin, so no other link of this invoice can begin the next checkout between the look and the end.
    PERFORM pg_advisory_xact_lock(hashtextextended(l.tenant_id || ' ' || l.target_id, 61));
    IF EXISTS (SELECT FROM gateway_public.pay_session s WHERE s.idempotency_key = p_key AND s.tenant_id = l.tenant_id
        AND s.invoice_id = l.target_id AND (s.ended_at IS NOT NULL OR EXISTS (SELECT FROM gateway_public.pay_session x
          WHERE x.tenant_id = s.tenant_id AND x.invoice_id = s.invoice_id AND x.attempt > s.attempt))) THEN
      v_status := 'expired';
    ELSE
      UPDATE gateway_public.pay_session s SET checkout_id = p_checkout_id, expires_at = p_expires_at
        WHERE s.idempotency_key = p_key AND s.tenant_id = l.tenant_id AND s.invoice_id = l.target_id
          AND coalesce(s.checkout_id, p_checkout_id) = p_checkout_id;
      v_status := CASE WHEN NOT FOUND THEN 'mismatch' WHEN p_expires_at <= l.at THEN 'expired' ELSE 'ok' END;
    END IF;
  END IF;
  PERFORM gateway_public.note_request(p_request_id, 'pay-start', v_status, l.reason, l.tenant_id, p_ref, p_nonce_hash);
  RETURN v_status;
END $$;

REVOKE ALL ON FUNCTION gateway_public.pay_begin, gateway_public.pay_finish FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_public.pay_begin, gateway_public.pay_finish TO gateway_public_runtime;
COMMIT;
