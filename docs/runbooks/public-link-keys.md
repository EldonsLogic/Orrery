# Runbook: public link signing keys (pay, accept, unsubscribe)

Status: draft (WEB-056), not run yet: no host project or keys exist ([web/public README](../../web/public/README.md), needs before go-live)
Owner: eldon

## Purpose
The public pages verify HMAC-signed links ([web/public/src/tokens.mjs](../../web/public/src/tokens.mjs)). Each purpose has its own key set, so a pay or accept key can rotate every few weeks while the low-harm unsubscribe key stays loaded for the ten-year life of an opt-out link. A key verifies only its own purpose: a leaked pay key cannot sign an unsubscribe or accept link. Go-live rule (partner decision on PR #560): no public route serves a real customer before this separation is in place.

## Preconditions
- Access to the host's environment settings for the `web/public` project. Keys live only there, in `PUBLIC_LINK_KEYS`; never in the repo, a log, a ticket or chat.
- Two people for a leak response: one changes keys, one confirms the checks in Verification.

## Key format
`PUBLIC_LINK_KEYS` is one JSON value with three sets, each `{ "active": "<kid>", "secrets": { "<kid>": "<secret>" } }`:
`{"pay":{"active":"p2","secrets":{"p1":"…","p2":"…"}},"accept":{"active":"a1","secrets":{"a1":"…"}},"unsubscribe":{"active":"u1","secrets":{"u1":"…"}}}`
- A kid is 1 to 16 characters `A-Z a-z 0-9 _ -`; never reuse a kid for a different secret within its set.
- A secret is 32 or more random bytes from a CSPRNG, base64url (43 characters), made fresh for each kid: `node -e "console.log(require('node:crypto').randomBytes(32).toString('base64url'))"`. Never a password, a word or a value used anywhere else.
- The same secret in two purposes, a missing set or a secret under 32 characters makes every route answer 503 (fail closed).

## Steps: routine rotation
Pay and accept (links live at most 14 days):
1. Generate a new secret and add it under a new kid in that set only; set `active` to the new kid; keep the old kid. Deploy.
2. Wait at least 14 days and 1 minute after the deploy that switched `active` (the longest link life plus clock skew). Old links keep working in this overlap.
3. Remove the old kid from that set. Deploy. Links signed with it now answer "not valid", which is expected after 14 days.

Unsubscribe (links live up to ten years):
1. Generate a new secret, add it under a new kid, set `active` to it. Deploy.
2. Keep every old unsubscribe kid loaded for ten years after the last link it signed. Never remove an unsubscribe key earlier: old opt-out links in people's mailboxes would then say "not valid", which breaks the opt-out right (PDPL objection, one-click unsubscribe). Revoking a single link is the port's job (it refuses a ref), not key removal.

## Steps: leak response
1. Find which set leaked (pay, accept or unsubscribe). The other sets are unaffected; do not rotate them in the same change unless they leaked too.
2. Pay or accept: add a new kid and make it active, and remove the leaked kid at once (no overlap). Deploy. Every unexpired link signed with it now answers "not valid"; ask the business to resend open pay and accept links.
3. Pay: review payment starts since the suspected leak time with the payment port for refs nobody was sent a link for. Accept: review acceptances recorded since the leak; treat any that the person did not expect as unconfirmed and ask again.
4. Unsubscribe: add a new kid and make it active, but keep the leaked kid loaded (removing it breaks every old opt-out link). The harm of a leaked unsubscribe key is that someone can opt people out; review opt-outs since the leak with the port and contact the affected people where the volume is unusual.
5. Record the incident per [incident response](../security/incident-response.md); never paste a secret into the record.

## Verification
- After each deploy: a freshly issued link of the rotated purpose works, and its token starts `v1.<new kid>.<purpose>.`.
- After a pay or accept rotation: an unsubscribe link issued before the rotation still works (the automated check is the WEB-056 test in `web/public/src/tokens.test.mjs` and `handler.test.mjs`).
- With a deliberately broken value (only on a preview): every route answers 503.

## Rollback
Put the previous `PUBLIC_LINK_KEYS` value back from the host's environment history and redeploy. Never roll back to a value that still holds a leaked pay or accept key.

## Who
Eldon (owner of `web/public`) until an operations owner is named.
