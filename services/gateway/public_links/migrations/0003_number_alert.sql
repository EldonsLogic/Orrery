-- WEB-061: what the gateway hears about a refused link, so that a person hears of a leaked key and of nothing else.
-- Run after 0002_pay_checkouts.sql, the same way and right after it; the order and the way back are at the top of 0002.
BEGIN;
SET LOCAL ROLE gateway_public_owner;

-- What stays of a link after its contact or company was removed (ADR-0190): two hashes of random values and a day. They
-- name no one and can only be matched by a call that holds the link. Written by the removal itself, whichever way it is
-- done. A mark is of use until the page's own end of the link, at most ten years; `removed_on` is there to end it.
CREATE TABLE gateway_public.removed_link (
  ref_hash bytea NOT NULL CHECK (octet_length(ref_hash) = 32),
  nonce_hash bytea NOT NULL CHECK (octet_length(nonce_hash) = 32),
  removed_on date NOT NULL DEFAULT current_date,
  PRIMARY KEY (ref_hash, nonce_hash)
);
CREATE FUNCTION gateway_public.mark_removed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO gateway_public.removed_link (ref_hash, nonce_hash)
    SELECT sha256(convert_to(g.ref, 'UTF8')), g.nonce_hash FROM gone g ON CONFLICT DO NOTHING;
  RETURN NULL;
END $$;
CREATE TRIGGER mark_removed AFTER DELETE ON gateway_public.issued REFERENCING OLD TABLE AS gone
  FOR EACH STATEMENT EXECUTE FUNCTION gateway_public.mark_removed();

CREATE INDEX audit_of_refused_link ON gateway_public.audit (request_id)
  WHERE reason IN ('no_link', 'other_kind', 'revoked', 'expired', 'not_issued');

-- Why this call's link was refused, as far as a person may have to hear of it. The page checks a link's signature before
-- it calls, so the first three mean that a key has leaked or that whoever signs links made something up:
--   'no_link': the ref was never made.
--   'not_issued': the number was not issued with this ref, whatever else is wrong with the link.
--   'other_kind': the ref belongs to a link of another kind.
--   'removed': a real link of a contact or company that was removed since. No one has to hear of it.
-- Null: none of these. The store asks it in the statement of the call itself, after the call, so an answer never comes
-- without it; the page gets `unknown` for all. It tells the public login nothing else of the audit. It has to stay
-- VOLATILE: a STABLE function would not see the new row.
CREATE FUNCTION gateway_public.refusal_of(p_region text, p_request_id text) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE a record; v_ref_hash bytea;
BEGIN
  PERFORM gateway_public.check_region(p_region);
  SELECT x.ref, x.nonce_hash, x.reason INTO a FROM gateway_public.audit x WHERE x.request_id = p_request_id
    AND x.reason IN ('no_link', 'other_kind', 'revoked', 'expired', 'not_issued') ORDER BY x.id DESC LIMIT 1;
  v_ref_hash := sha256(convert_to(a.ref, 'UTF8'));
  -- `accept-document` sends no number, so there only the ref can be judged.
  RETURN CASE
    WHEN a.reason = 'no_link' AND NOT EXISTS (SELECT FROM gateway_public.removed_link r WHERE r.ref_hash = v_ref_hash)
      THEN 'no_link'
    WHEN a.nonce_hash IS NOT NULL
      AND NOT EXISTS (SELECT FROM gateway_public.issued i WHERE i.ref = a.ref AND i.nonce_hash = a.nonce_hash)
      AND NOT EXISTS (SELECT FROM gateway_public.removed_link r
                      WHERE r.ref_hash = v_ref_hash AND r.nonce_hash = a.nonce_hash) THEN 'not_issued'
    WHEN a.reason = 'no_link' THEN 'removed'
    WHEN a.reason = 'other_kind' THEN 'other_kind' END;
END $$;

REVOKE ALL ON FUNCTION gateway_public.refusal_of, gateway_public.mark_removed FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_public.refusal_of TO gateway_public_runtime;
COMMIT;
