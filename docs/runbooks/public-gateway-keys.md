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
- A key id is the environment's name (1 to 12 of `a-z 0-9`), a hyphen and a number without a zero in front: `prod-1`, `staging-3`; at most 16 characters. A gateway of another region is another environment with a name (`prodeu-1`) and a secret of its own: the signature does not name the host, so a call to one would be good at the other. Use the next number for each new secret and never an old one again: the audit names the key id of every call.
- A secret is 32 random bytes as base64url (43 characters), made for one environment: `node -e "console.log(require('node:crypto').randomBytes(32).toString('base64url'))"`. The command prints it: run it on a trusted machine, paste the value straight into the setting, then clear the scrollback.
- It is never a link key or a rate-limit secret. The page checks this against the ones it holds and opens no port if one matches; the gateway holds no link key and cannot check.
- The gateway's route does not start with an empty set, a key id of another environment or shape, one secret under two ids, a name twice, or a secret that is short, has any other character in it, has fewer than 16 different characters, or is the published one of the test vectors. The page refuses such a secret too.
- **Production only.** The page's production values are set for the host's Production environment only, never for "all environments": a preview runs the code of a branch, and that code could read them. The page also refuses a key that does not fit the deploy: one that starts with `prod` anywhere but on production, any other one on production, and every key where the deploy does not say what it is. Name every production environment so that it starts with `prod`, and no other.

## Before anything hosts the route
Whoever builds the service that hosts `PublicLinksRoute` ticks every line, with where it was checked:
- [ ] The route is at the root of an https origin. Nothing on the way changes the path, the body or the four `x-seshna-` headers.
- [ ] The host's clock is kept in step, and someone hears of it before it is 60 seconds off.
- [ ] A read in which nothing arrives ends after 5 seconds at most, for the headers and for the body. The route itself ends a body that takes longer than 5 seconds in all, but cannot interrupt one read.
- [ ] A connection whose body the route did not read is closed. If it stayed open, the rest of the body would be taken for the next request.
- [ ] The number of calls per address is limited in front of the route, most of all of those that got 401. The calls of the page itself come from few addresses, so the limit leaves room for them. The route reads no body before the key id and the time fit, and writes at most 60 lines a minute per process for unsigned calls that got 401 and 60 for those with any other status; it does not limit calls.
- [ ] Each process serves more than 8 calls at once, or `most_waiting` of `PublicLinks` is set below the number it serves. If all of them can wait for payments, a slow payments service stops opt-outs.
- [ ] A call that hangs is ended by the host. The payments service has to keep to the time it is given, and nothing here can make it.
- [ ] The six alerts of `adapter.py` reach a person. Each was raised once on purpose and arrived. Those with the same name and ref are put together, because all but `public_links_checkout_stuck` go out at every such call.
- [ ] Someone hears of it when the log line `payments service failed` comes often. One failed click that nobody repeats raises no alert.
- [ ] The migrations ran and the code was started in the order that stands at the top of `0002_pay_checkouts.sql`.
- [ ] The rule of the gateway's README on verified users in audit records is settled for these calls ([ADR-0190](../decisions/ADR-0190-the-store-behind-the-public-links.md), "Open before acceptance").

## Steps: first setup
1. Make the secret. Load it at the gateway, `{"prod-1": "<secret 1>"}`, and start the service.
2. Set the three `PUBLIC_GATEWAY_*` values of the page **for the Production environment only**, and deploy. A preview or a staging deploy gets the address and a key of its own environment, or none.
3. Do the checks in Verification.

## Steps: routine change
The page keeps working throughout, if the order is kept.
1. Make a new secret under the next key id. Add it at the gateway beside the old one, `{"prod-1": "<secret 1>", "prod-2": "<secret 2>"}`, and restart every instance: the key set is read at the start.
2. Set the page's key id and secret to the new one, together, and deploy.
3. Wait until no instance of the old page deploy runs and the gateway's audit shows no call with the old key id for ten minutes.
4. Take the old key out at the gateway, `{"prod-2": "<secret 2>"}`, and restart every instance.

## Steps: after a leak
1. At once, and in one change at the gateway: put a new secret in under the next key id and take the leaked key out, `{"prod-3": "<secret 3>"}`. Restart every instance. The new key goes in with the same change because an instance does not start with an empty set, and a host that keeps the old instances until new ones run would go on taking the leaked key. It works until the last instance that had it has stopped: look that none is left. If a routine change was under way, both of its keys go. All public pages now answer 503, opt-outs included; that is meant.
2. Set the page's key id and secret to the new one, together, and deploy. The pages work again.
3. Read the gateway's audit from the suspected time on, by the leaked key id. With this secret alone nobody can accept a document, opt anyone out or open a payment page: that also takes a ref and the link number issued with it. A ref alone shows the title and version of a document, and shop addresses can be tried out.
4. Look for the alerts `public_links_number_not_issued`, `public_links_ref_not_issued` and `public_links_other_kind` in the same time. They come from calls with made-up links. Calls that the page itself sent (its host's log has them) mean that a link key has leaked as well: follow the [link key runbook](public-link-keys.md).
5. Find out what else that place held. The link keys sit in the same settings as the page's secret, so a leak of the page's settings is a leak of both.
6. Record the incident per [incident response](../security/incident-response.md), without the secret.

## After the database was restored from a backup
The store has forgotten what happened since the backup, and the key is not the cause:
- Links made since then are not on its list. Each click raises `public_links_ref_not_issued`. Compare the time of the alerts with the time of the backup before you treat them as a leak, and send those people new links.
- Opt-outs since then are gone. Send no mail until they are back: from the table `opt_out` of the old database if it can still be read, else each company has to be told that some are missing.
- Links used since then work once more, and links withdrawn since then work again. Withdraw those again, and compare the acceptances with what they started.
- Contacts and companies removed since then are back. Remove them again; the marks of the removal went with them. Which ones, only a record of removals kept outside this database can say. **That record does not exist yet:** removals are done by hand ([ADR-0190](../decisions/ADR-0190-the-store-behind-the-public-links.md)) and nothing here lists them. Until it exists, no backup of this database is restored for real links.

## Verification
- A synthetic link of each kind completes, and the audit row of the call names the new key id.
- On a preview of the page that has no key of its own every link answers 503, and `/store/<shop>` too. If the production values are set there by mistake, the page's log says `public_pages_gateway_port_misconfigured setting=PUBLIC_GATEWAY_KEY_ID`: take them out there and change the key, because the code of that preview could read it. `setting=VERCEL_ENV` means that the host does not tell the page which kind of deploy it is.
- After a key was taken out: a call signed with it gets 401, and the gateway's log says `public_links_route status=401 reason=unknown_key`.
- 408 with `slow`, many of them: someone holds connections open; look at the host's limits.
- When more than 60 calls a minute get 401, the log says so once and gives the number left out with the next such call after that minute. A line that is looked for may be among them, so look again when the calls stop.
- 401 with another reason: `bad_signature`, the two sides hold different secrets under one key id; `bad_time`, a clock is off; `bad_header`, something between the two changes or drops the four `x-seshna-` headers.

## Rollback
Put the page's previous key id and secret back only while the gateway still takes them. Never go back to a value that has leaked, and remember that the host's history of settings keeps it.

## Who
Eldon for the page, the owner of `services/gateway` for the gateway, until an operations owner is named.
