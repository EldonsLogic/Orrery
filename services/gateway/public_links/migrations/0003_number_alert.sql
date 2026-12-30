-- WEB-061: the two refusals a person must hear of. Run after 0002_pay_checkouts.sql, the same way.
BEGIN;
SET LOCAL ROLE gateway_public_owner;

CREATE INDEX audit_of_not_on_list ON gateway_public.audit (request_id) WHERE reason IN ('not_issued', 'no_link');

-- 'not_issued': this call named a link number that was not issued with its ref. 'no_link': it named a ref that is not
-- on the list at all. Null: neither. The page checks a link's signature before it calls, so either a key has leaked or
-- whoever signs links made something up. The store asks it in the statement of the call itself, after the call, so an
-- answer never comes without it; the page still gets `unknown`. It tells the public login nothing else of the audit. It
-- has to stay VOLATILE: a STABLE function would not see the new row.
CREATE FUNCTION gateway_public.not_on_list(p_region text, p_request_id text) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM gateway_public.check_region(p_region);
  RETURN (SELECT a.reason FROM gateway_public.audit a
          WHERE a.request_id = p_request_id AND a.reason IN ('not_issued', 'no_link') ORDER BY a.id DESC LIMIT 1);
END $$;

REVOKE ALL ON FUNCTION gateway_public.not_on_list FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_public.not_on_list TO gateway_public_runtime;
COMMIT;
