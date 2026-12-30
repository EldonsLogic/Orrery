-- WEB-061: the checkouts of pay links. Run after 0001_public_links.sql, the same way.
BEGIN;
SET LOCAL ROLE gateway_public_owner;

-- One row per checkout asked of the payments service, counted per invoice: two links for one invoice share it, or the
-- customer could pay twice. The next one is made only when the last one has expired. `ref` is the link that asked
-- first.
CREATE TABLE gateway_public.pay_session (
  idempotency_key uuid PRIMARY KEY,
  ref text NOT NULL,
  attempt int NOT NULL,
  tenant_id text NOT NULL,
  invoice_id text NOT NULL,
  checkout_id text CHECK (checkout_id ~ '^[\u0021-\u007e]{1,128}$'),  -- null until the payments service has answered
  expires_at timestamptz,
  UNIQUE (tenant_id, invoice_id, attempt),
  FOREIGN KEY (ref, tenant_id, invoice_id) REFERENCES gateway_public.link (ref, tenant_id, target_id)
);

-- The words of pay links in the audit, next to the ones of 0001.
ALTER TABLE gateway_public.audit
  DROP CONSTRAINT audit_action_check, DROP CONSTRAINT audit_status_check, DROP CONSTRAINT audit_reason_check,
  ADD CONSTRAINT audit_action_check CHECK (action IN ('claim', 'unsubscribe', 'accept-document', 'accept', 'storefront',
    'other', 'issue-link', 'revoke-link', 'publish-document', 'set-storefront', 'pay-start')),
  ADD CONSTRAINT audit_status_check CHECK (status IN ('ok', 'used', 'unknown', 'stale', 'refused', 'begun', 'pending',
    'expired', 'mismatch')),
  ADD CONSTRAINT audit_reason_check CHECK (reason IN ('no_link', 'other_kind', 'revoked', 'expired', 'not_issued',
    'no_document', 'replayed', 'bad_request', 'payments_unavailable', 'payments_bad_answer', 'payments_other_answer'));

-- Before the payments service is asked. The same key until its checkout has expired, so a repeat gets the same one. The
-- company and invoice go to the gateway, which needs them to ask; the page never gets them.
CREATE FUNCTION gateway_public.pay_begin(p_region text, p_request_id text, p_ref text, p_nonce_hash bytea,
    OUT status text, OUT tenant_id text, OUT invoice_id text, OUT idempotency_key uuid)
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
    IF s.ref IS NULL OR s.expires_at <= v_now THEN
      idempotency_key := gen_random_uuid();
      INSERT INTO gateway_public.pay_session (idempotency_key, ref, attempt, tenant_id, invoice_id)
        VALUES (idempotency_key, p_ref, coalesce(s.attempt, 0) + 1, l.tenant_id, l.target_id);
    END IF;
  END IF;
  PERFORM gateway_public.note_request(p_request_id, 'pay-start', status, l.reason, l.tenant_id, p_ref, p_nonce_hash);
END $$;

-- After it answered. The link is looked at again: it may have been withdrawn meanwhile. 'expired': begin once more.
-- 'mismatch': another checkout than this key had before.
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
  ELSIF p_state IS DISTINCT FROM 'open' OR num_nulls(p_checkout_id, p_expires_at) > 0 THEN
    RAISE EXCEPTION 'bad checkout';
  ELSE
    UPDATE gateway_public.pay_session s SET checkout_id = p_checkout_id, expires_at = p_expires_at
      WHERE s.idempotency_key = p_key AND s.tenant_id = l.tenant_id AND s.invoice_id = l.target_id
        AND coalesce(s.checkout_id, p_checkout_id) = p_checkout_id;
    v_status := CASE WHEN NOT FOUND THEN 'mismatch' WHEN p_expires_at <= l.at THEN 'expired' ELSE 'ok' END;
  END IF;
  PERFORM gateway_public.note_request(p_request_id, 'pay-start', v_status, l.reason, l.tenant_id, p_ref, p_nonce_hash);
  RETURN v_status;
END $$;

REVOKE ALL ON FUNCTION gateway_public.pay_begin, gateway_public.pay_finish FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_public.pay_begin, gateway_public.pay_finish TO gateway_public_runtime;
COMMIT;
