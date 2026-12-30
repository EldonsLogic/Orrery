-- WEB-061: the one refusal a person must hear of. Run after 0002_pay_checkouts.sql, the same way.
BEGIN;
SET LOCAL ROLE gateway_public_owner;

CREATE INDEX audit_of_unissued_number ON gateway_public.audit (request_id) WHERE reason = 'not_issued';

-- True: this call named a link number that was not issued with its ref. The page checks a link's signature before it
-- calls, so either a key has leaked or whoever signs links made up the number. The store asks it in the statement of
-- the call itself, after the call, so an answer never comes without it; the page still gets `unknown`. It tells the
-- public login nothing else of the audit. It has to stay VOLATILE: a STABLE function would not see the new row.
CREATE FUNCTION gateway_public.number_not_issued(p_region text, p_request_id text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  PERFORM gateway_public.check_region(p_region);
  RETURN EXISTS (SELECT FROM gateway_public.audit a WHERE a.request_id = p_request_id AND a.reason = 'not_issued');
END $$;

REVOKE ALL ON FUNCTION gateway_public.number_not_issued FROM PUBLIC;
GRANT EXECUTE ON FUNCTION gateway_public.number_not_issued TO gateway_public_runtime;
COMMIT;
