# ADR-0119: Per-purpose signing keys for public links

Status: Proposed
Owner: eldon
Approved by: pending (the two points under "Open before acceptance" need both founders)

## Context
The public pages (`web/public`) act on three kinds of signed link: pay, accept and unsubscribe. The HMAC key that signs a link is the only thing that authorises it, so the key design is an auth decision and RULES 42 asks for an ADR. PR #630 (WEB-056) built the design; the partner's review of #630 (Medium 1) found no ADR covering it. The go-live rule comes from the partner's decision on PR #560 (recorded in the WEB-056 row): no public route serves a real customer before the keys are split per purpose. Pay and accept links live at most 14 days; an opt-out link must keep working for its whole life (ten years, `PURPOSES` in [tokens.mjs](../../web/public/src/tokens.mjs)) because of the PDPL objection right and one-click unsubscribe. One shared key would force the long-lived, low-harm unsubscribe key and the short-lived, higher-harm pay key onto the same rotation.

## Decision
1. **One key set per purpose.** `PUBLIC_LINK_KEYS` holds `pay`, `accept` and `unsubscribe`, each `{ active, secrets: { kid: secret } }`. A link is checked only against the set of the purpose its route expects (taken from the URL path, never from the token); the purpose inside the token is under the MAC and must match. Accept confirmation proofs use the accept set. A key from one set never signs or verifies anything for another.
2. **Secret floor.** A secret is at least 43 characters of base64url (`A-Z a-z 0-9 _ -`), the output of 32 CSPRNG bytes as the [key runbook](../runbooks/public-link-keys.md) generates it. The floor checks shape only: it cannot prove a secret is random (43 equal letters pass), so the runbook's generation step is the control for randomness.
3. **Fail closed.** A missing set, an array where an object belongs, a bad kid, an `active` that is not a string naming a loaded kid, a secret under the floor or outside base64url, or one secret under two kids (in one set or across sets) makes every route answer 503. The old single-set format is refused; nothing was deployed, so there is no migration.
4. **Key life.** Pay and accept keys rotate with an overlap of 14 days and 1 minute (longest link life plus clock skew), then the old kid is removed. An unsubscribe key stays loaded for ten years after the last link it signed and is never removed earlier; revoking one opt-out link is the port's job (it refuses a ref), not key removal.
5. **Leak response.** A leaked pay or accept kid is removed at once (no overlap; open links are resent). A leaked unsubscribe kid is replaced as active but stays loaded, because removing it would break every older opt-out link. See "Open before acceptance" for the risk this leaves.

## Open before acceptance (founders to decide; not decided here)
- **Leaked unsubscribe key: accept the risk?** While a leaked unsubscribe kid stays loaded, whoever holds it can make working opt-out links, so they can opt people out of messages. The only controls are the port refusing a ref and a review of opt-outs after the leak. To decide: do both founders accept this risk as stated, or require something else (for example a code path that answers an unknown or retired unsubscribe kid with a page offering another way to opt out, which would let a leaked kid be removed)?
- **Opt-out list and undo before go-live?** Proposed as a go-live requirement: the port can list the opt-outs made since a given time and undo them. No port does this yet. To decide: is this a go-live requirement, and which row owns it?

The runbook marks both points and the issuer section "pending founders' confirmation"; those markers stay until this ADR is accepted.

## Alternatives rejected
- One shared key set for all purposes: a pay key would have to stay loaded for ten years, and a leaked pay key could sign opt-out and accept links.
- Subkeys derived per purpose from one master secret (allowed by the WEB-056 row; not chosen in #630, reasoning is the author's): one leaked master breaks all three purposes, and the unsubscribe subkey could not outlive a rotated master without keeping the master.
- Removing a leaked unsubscribe key at once: breaks every older opt-out link, which the opt-out right does not allow.
- A length floor without a character check: a secret and the same secret with a trailing zero byte are one HMAC key under two strings, so the duplicate check would miss them.

## Consequences
- Pay and accept keys can rotate often without touching opt-out links; tests show a pay rotation leaves old unsubscribe links valid and a pay key cannot sign an unsubscribe or accept link.
- Three secrets to generate, load and rotate instead of one; the issuer (gateway adapter, WEB-061) will hold copies too, so the runbook's issuer order applies once it exists.
- Removing an unsubscribe key early is prevented by the runbook only, not by code.
- The accept port receives no key id, so a leak review cannot list acceptances made under a leaked accept kid until WEB-061 records it.
- Real keys are generated and loaded only at go-live, per the runbook.

## Supersedes
none
