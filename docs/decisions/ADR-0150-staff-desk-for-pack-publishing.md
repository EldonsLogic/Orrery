# ADR-0150: Staff sign off and publish a country tax pack at one desk (WEB-050, Tier 3)

Status: Proposed
Owner: eldon
Approved by: pending. Needs Eldon's line-by-line read (ADR-0031), the partner's own read, and the partner's word on item 8, because the routes are in the partner's lane. Security reviews (RULES 42) with another model on PR #1014, both PASS: claude-sonnet-5-6 at `132710ab3` (one Medium, eight Lows) and, for the partner's side, claude-sonnet-5-5 at `1ac18944a` (one Medium, seven Lows). This text and the code now answer both; the commits after `1ac18944a` still need their own look.

Plan ID: WEB-050.

## Context
- CMP-038 built the rules of a publish (`services/control-plane/packpublish/workflow.py`): two sign-offs, one accountant of the market and one founder, then one new entry in the country's index. `sign_off` and `publish` take the signer, the role and the MFA result from whoever calls them. Until now nobody did.
- The screen of WEB-050 runs on an in-memory port. It names a draft and a role, and gets back "ok" or a code. That is not enough to sign anything real.
- SEC-026 (#935, [ADR-0047](ADR-0047-mfa-design.md) F2) gave identity a single-use ticket for one act: `step_up_for` checks a code and binds the ticket to a person, a session, an action, a target and a digest. `redeem_step_up` spends it.
- Eldon decided on 2026-12-04 that packs get their own permission, `packs.view`, instead of the one of the component factory ([log](../log/2026-12-04-eldon-claude-code-web-050-sam-review-fixes.md), Q-470).

## Decision
1. **One caller.** `packpublish/desk.py` (`PackDesk`) is the only caller of `sign_off` and `publish` for staff. A request carries a draft id, a digest and a ticket. For a sign-off it can also carry the signer's own signature. The desk finds out everything else itself.

   | What `PackPublisher` takes | Where the desk gets it |
   |---|---|
   | `signer_id`, `actor.subject` | the verified staff token |
   | `actor.token_id` | the bare id of the verified token. `PackPublisher` writes it as `jti:` plus the id in every entry and pin, because a bare id can begin with `-` or `_` (about one in 32) and the contract's `ref` cannot. A caller that puts `jti:` in front itself is refused |
   | `role` | the roster (item 2) |
   | `mfa {assertionRef, method, authTime}` | the spent ticket: `stepup:` plus the ticket's SHA-256, `totp`, and the earliest moment the code can have been checked (now minus the ticket's lifetime) |
   | `signature` | the request; production requires it, dev and staging do not (Q-652) |
   | `sign_offs` | the stored draft, only those that still count (item 5) |
   | `request_id` | `packs.publish:` plus the ticket reference, so one ticket is one try |

2. **The roster gives the role.** A role, signer or country in the request is not read.
   - Founder: `TrustedSigners.founder_login` names the person **and** identity marks the account as a founder. If only one of them says so, the person has no role at all, and in particular is not the accountant.
   - Accountant: `TrustedSigners.accountant_name(country, person)` names the person for that country.
   - The session must be a staff session of a human who signed in with MFA, on an active account, at the current session version.
3. **Who may view (Q-470).** `packs.view` means: a person on the roster reads the drafts of the countries they sign for. A founder signs for all four. Everybody else is refused, and a draft of another country answers like one that does not exist (`PP-020`). `PackDesk(viewer_role=...)` can name one staff role that reads the drafts of all countries and can do nothing else. Each of its reads is written to the audit store first (`country_pack.drafts_read`, with the drafts that were read); without that entry it gets no data (`PP-030`). The setting is empty, so only signers read, until both founders have said yes to `platform_admin` (Q-990, see below).
4. **One ticket for each act, bound to what was on the screen.**
   - The browser builds a digest from the draft it has on screen: the draft id, the versions, the kind of change, the review, each piece of evidence with its note and file hash, each changed value with the old and the new one, and the fingerprints of the base version and of the draft. The screen shows every one of these. A sign-off adds the role. A publish adds the two sign-offs. The exact array is in `packpublish/stepup.py`, with a worked example in [contracts/pack-publish-routes.json](../../contracts/pack-publish-routes.json) that the Python tests and the web tests both check.
   - The desk builds the digest again from its own row. A different digest is refused (`PP-020`) before the ticket is spent. A ticket for another act, draft or digest, or from another session, pays for nothing (`PP-013`).
   - Publishing needs a ticket of its own. The code of a sign-off does not publish.
   - After the ticket is spent, the desk asks everything again. Any difference refuses.
5. **Two different people.** The two sign-offs must belong to two humans by identity's own rule (`same_human_as_any`: linked accounts and shared verified channels). Two different ids are not enough. No answer from identity refuses. The accountant may also not be any other founder under a second account, else two founders could publish without an accountant. One of the two signers publishes. A sign-off counts only while all of these hold: the draft is exactly what the signer saw, the signer's account is active, their sessions have not been ended since, and the roster still gives them that role. It must also be on record in the pack store, which counts a signer only after the entry of item 6 is written. A changed draft drops both sign-offs.
   - The first sign-off of a version fixes its evidence and its review reference ([ADR-0152](ADR-0152-first-country-pack-version-of-a-company.md), Consequences). A draft that changes one of them and keeps the version can be saved, but nobody can sign it, also when its content or its kind of change is another one: the correction needs a new version. The desk refuses (`PP-023`) before it spends the ticket. If the first sign-off lands between that check and the signature, the signature is refused with the same code and the ticket is spent.
6. **What is logged.**
   - The audit store gets one entry before each change: `country_pack.draft_saved`, `country_pack.sign_off`, `country_pack.publish`. Each names the person, the token id, the draft, the version and the content digest. A sign-off and a publish also name the ticket reference. A sign-off has one entry `country_pack.sign_off`, which `PackPublisher` writes with the evidence and the review reference in it. It is written after `country_pack.sign_off.requested`, which says what was asked for, and it names that request. A sign-off that fails after its request leaves `country_pack.sign_off.refused` with the reason. If the entry cannot be written, nothing changes (`PP-030`): the pack store fixes the references and counts the signer only after it. An entry without a matching change is therefore possible and means "tried". The reads of item 3 are logged the same way, each with an entry of its own.
   - Each refusal by the desk, and each body that `PackRoutes` cannot read, goes to the security stream with the person, the draft, the code, the ticket reference and whether the ticket was spent. This is best effort: a stream that is down does not turn a refusal into something else.
   - The ticket and the authenticator code are never logged. Identity writes its own audit of the code check.
7. **A failure in the middle.** The country's index decides whether a version is published. The draft row never does. The index knows a version by its content only, so before the desk calls a draft published it also compares the stored record with it: the kind of change, the review, the evidence and the list of changes. A record that is missing or cannot be read refuses (`PP-031`).

   | What happens | What the person gets | State afterwards |
   |---|---|---|
   | Identity or the roster does not answer | `PP-032` | nothing changed |
   | The audit entry cannot be written | `PP-030` | nothing changed, ticket spent |
   | The pack store cannot be read | `PP-031` | nothing changed |
   | Someone signs or changes the draft at the same moment | `PP-025`, or `PP-012` when that change dropped a sign-off the publish needs | nothing saved for this person, ticket spent |
   | A sign-off is saved but the answer is lost | the stored row is read: signed, or `PP-041` | a retry finds the sign-off and answers "signed" without a new ticket |
   | A publish is refused at the last step, or its commit gives no clear answer | the index is read: published, else the refusal or `PP-041` | a retry finds the version in the index and publishes nothing |
   | Another draft with the same version and content was published | `PP-024`; the list shows this one as a draft, not as published | nothing changed, no ticket spent unless the other one landed in between |
   | Both signers publish at once | both get "published", at whichever step of the second one the first one lands | one index entry, one record |

   `PP-041` means "we do not know yet". The screen says so, reads the list again, and never claims that nothing changed.
8. **The routes, for the partner's lane (described, not built).** No plan row covers them. The desk's side is `packpublish/routes.py` (`PackRoutes`): it takes verified claims and the raw body, and returns a status and a body.

   | Route | Hands over to |
   |---|---|
   | `GET /v1/staff/packs/drafts` | `PackRoutes.list(claims)` |
   | `POST /v1/staff/packs/sign-off/{draftId}` | `PackRoutes.sign_off(claims, draftId, raw)` |
   | `POST /v1/staff/packs/publish/{draftId}` | `PackRoutes.publish(claims, draftId, raw)` |
   | `POST /v1/staff/step-up` with `{code, action, target, digest}` | `MfaService.step_up_for(claims, ...)`, answers `{ticket}` |

   The gateway checks the token with `verify_staff_human_token` (PLT-051), needs the staff realm, takes its usual protection against requests from other sites, logs the request without the body, and marks the answers as not to be cached. The step-up route has a rate limit and logs neither the code nor the ticket.
9. **Preparing a draft has no route.** `PackDesk.save_draft` exists for the stores and the tests. Only a signer of the country can call it, and the list of changes is always computed by `PackPublisher.draft`, never handed in. It saves nothing that the screen would refuse to show; the limits (200 characters a note, 100 pieces of evidence, 10,000 changes) and the form of a country, a draft id, a pack id and a version are in the contract file, and the desk and the browser are tested against it. One version and content is saved in one draft only: a second one is refused with `PP-001`, or with `PP-024` once the first is published. Until something prepares drafts, the real list stays empty.
10. **The screen.** `createHttpPort` (`web/app/src/packpublish/httpPort.ts`) speaks item 8. It is used only when the build sets `NEXT_PUBLIC_PACKS_LIVE=1`. The default stays the in-memory port with its sample note. The screen shows each value in full, because a person signs all of it.

## Known limits
- **Production signs nothing yet.** Identity has authenticator codes only, and Q-652 asks for each signer's own security key. The desk refuses with `PP-014` before it spends the ticket (CMP-045, CMP-054).
- The signed statement ([ADR-0071](ADR-0071-country-pack-store-and-signed-loader.md) 1.4) covers the content, the changes and the kind of change. It does not cover the evidence, the follow-up review or the base version. The ticket and the stored sign-off cover them here, but the published record alone does not prove them. Changing the statement changes the partner's loader, so it is not done here.
- The first version of a country has no published base to compare with. The screen says so. The list of changes is then not the whole pack.
- `redeem_step_up` does not return when the code was checked, so `authTime` in the record is up to 120 seconds too early, never too late.
- A recovery code also buys a ticket, and the record then still says `totp`. Identity would have to return the method.
- The `jti:` form is needed wherever a token id is stored as a `ref`. In `packpublish/`: `publish`, `rollback_pin` and `apply_change` (withdrawal, floor raise, follow-up closure), all done here in `Actor`. In `packupgrade/`: the scheduler (`_request`) and the pin registry (`_actor`, also used by `firstpins.py`), which CMP-047 changes in its own PR (#1021); there the caller passes the finished form.
- A founder's second account is recognised through identity's links and shared verified channels, against the founders whose account is active. An account that nobody linked, or one linked only to a founder account that was switched off, is not recognised. What prevents that case is the signer list itself: a person appears on it as an accountant only through a reviewed change.
- A draft that is saved at the moment its publish commits can replace the published version's row, and the screen then shows the new draft only. The index and the record stay right. No route saves drafts today; the real draft store must refuse such a write in the same transaction (CMP-054, stated at `DraftStore` in `ports.py`).
- Two drafts with the same version and content that are saved at the same moment can both land, until the real draft store refuses the second one (stated at the same place). Only the one that went out is then shown as published. After a withdrawal both are shown as withdrawn, because the index keeps no publish id for a withdrawn version.
- A session that is ended between the last check and the write still completes that one write.

## Answered on Eldon's side
Q-990: who, besides the signers, may read the drafts? The recommended option: `platform_admin`, read only, all countries, so that someone can help when a publish fails, and only once each read is logged on the server first (built, item 3). Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it.

Eldon's side: yes (general word); partner: pending. Until the partner's yes, only signers read. The web console has no `platform_admin` role yet; its staff roles wait for the staff-role ADR of Q-225.

## Alternatives rejected
- Send the role with the request and compare it with the roster: one more value to get wrong, and the roster already gives one role per person and country.
- One code for signing and publishing: the second signer would publish without saying so.
- Bind the ticket to `statementDigest` only: evidence, review and base could change under a ticket.
- Mark the draft row as published after the commit: a lost second write would offer the version for publishing again.
- Reuse `factory.view`: Eldon decided otherwise, and it would show tax drafts to every component reviewer.

## Consequences
- With this accepted, the partner can build item 8 against a fixed shape, and CMP-054 replaces the fakes behind it: the roster, the audit store, the pack store, a draft store that writes only on the expected row number and never over a published version, and the signature check.
- Staff who are neither founder nor accountant no longer see the menu entry. An accountant needs a staff role in the console before the entry shows (Q-225); the desk itself goes by the roster alone.
- The contract file is a draft until this record is accepted.

## Supersedes
None.
