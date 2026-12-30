# Runbook: the secret between the public pages and the gateway

Status: draft (WEB-061), not run yet: no public address, host or real secret exists
Owner: eldon

## Purpose
The public pages (`web/public`) sign every call to the gateway, and the gateway's route answers only signed calls ([wire rules](../../web/public/README.md#gateway-wire-rules-web-061), [ADR-0189](../decisions/ADR-0189-signed-calls-from-the-public-pages-to-the-gateway.md), Proposed). This is how that secret is made, loaded, changed and replaced after a leak. The keys that sign the links themselves have [their own runbook](public-link-keys.md).

## Preconditions
- Access to the settings of the `web/public` project and of the service that hosts the gateway's route. The secret lives in those two places only; never in the repo, a log, a ticket or chat.
- Both clocks in step. A difference of more than 60 seconds stops every public page.
- Two people for a leak: one changes the keys, one confirms the checks in Verification.

## Key format
- **Page:** `PUBLIC_GATEWAY_KEY_ID` and `PUBLIC_GATEWAY_SECRET`, one key at a time, next to `PUBLIC_GATEWAY_URL`.
- **Gateway:** one JSON object with every key it takes, `{"prod-1": "<secret>"}`, and the name of its environment. The hosting service gives both to `GatewayKeys` (`services/gateway/public_links/route.py`). That service is not built; write the names of its two settings here when it is.
- A key id is the environment's name (1 to 12 of `a-z 0-9`), a hyphen and a number: `prod-1`, `staging-3`; at most 16 characters. Use the next number for each new secret and never an old one again: the audit names the key id of every call.
- A secret is 32 random bytes as base64url (43 characters), made for one environment: `node -e "console.log(require('node:crypto').randomBytes(32).toString('base64url'))"`. The command prints it: run it on a trusted machine, paste the value straight into the setting, then clear the scrollback.
- It is never a link key or a rate-limit secret. The page checks this against the ones it holds and opens no port if one matches; the gateway holds no link key and cannot check.
- The gateway's route does not start with an empty set, a key id of another environment, one secret under two ids, a name twice, or a secret that is short or has any other character in it.

## Steps: first setup
1. Make the secret. Load it at the gateway as `<environment>-1` and start the service.
2. Set the three `PUBLIC_GATEWAY_*` values of the page and deploy.
3. Do the checks in Verification.

## Steps: routine change
The page keeps working throughout, if the order is kept.
1. Make a new secret under the next key id. Add it at the gateway beside the old one and restart every instance: the key set is read at the start.
2. Set the page's key id and secret to the new one, together, and deploy.
3. Wait until no instance of the old page deploy runs and the gateway's audit shows no call with the old key id for ten minutes.
4. Take the old key out at the gateway and restart every instance.

## Steps: after a leak
1. Take the leaked key out at the gateway at once and restart every instance. It works until the last instance that had it has stopped. All public pages now answer 503, opt-outs included; that is meant.
2. Load a new secret under the next key id at the gateway, then on the page, and deploy.
3. Read the gateway's audit from the suspected time on, by the leaked key id. With this secret alone nobody can accept a document, opt anyone out or open a payment page: that also takes a ref and the link number issued with it. A ref alone shows the title and version of a document, and shop addresses can be tried out.
4. Look for the alerts `public_links_number_not_issued` and `public_links_ref_not_issued` in the same time. They come from calls with made-up links. Calls that the page itself sent (its host's log has them) mean that a link key has leaked as well: follow the [link key runbook](public-link-keys.md).
5. Find out what else that place held. The link keys sit in the same settings as the page's secret, so a leak of the page's settings is a leak of both.
6. Record the incident per [incident response](../security/incident-response.md), without the secret.

## Verification
- A synthetic link of each kind completes, and the audit row of the call names the new key id.
- After a key was taken out: a call signed with it gets 401, and the gateway's log says `public_links_route status=401 reason=unknown_key`.
- 401 with another reason: `bad_signature`, the two sides hold different secrets under one key id; `bad_time`, a clock is off; `bad_header`, something between the two changes or drops the four `x-seshna-` headers.

## Rollback
Put the page's previous key id and secret back only while the gateway still takes them. Never go back to a value that has leaked, and remember that the host's history of settings keeps it.

## Who
Eldon for the page, the owner of `services/gateway` for the gateway, until an operations owner is named.
