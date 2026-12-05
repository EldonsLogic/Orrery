# ADR-0085: Access tokens carry `kind` and `sid`; staff changes use dual control

Status: Proposed
Owner: eldon
Approved by: pending

## Context
PLT-034 (PR 473, line-by-line review item 25) adds two claims to every access token and tightens who may change restricted staff fields. Consumers outside the identity library read tokens, so the change needs a record.

## Decision
- Every access token carries `kind` (`human` or `service`; `agent` is refused until agent run tokens exist, Q-150) and `sid`, a stable session id that survives refresh rotation and differs per sign-in. Both are required: a token without a non-empty `sid`, or with an unknown `kind`, is refused at encode and decode. Customer tokens are always `human`.
- The claim set is closed, so tokens issued before this change fail decode. **Release note: every live session ends at deploy; people sign in again once.** Refresh records without a session id are refused (IDN-020) for the same reason.
- Staff routes verify with `verify_staff_human_token`; services verify with `verify_service_token`. The both-kinds verify is internal (`_verify_staff_any`), not public.
- Service tokens come from a verified-workload object (id, issuer, expiry) checked against the account's registered workload and the trusted issuers; each issue is audited with the workload id.
- Staff link, unlink and founder changes need a second approver (a different `platform_admin` or an active founder, never the requester or a party to the change, and never an account of the same person as either: one whose link group meets theirs, in either direction or through a chain, or that shares a verified channel with it; a link that cannot be read fails closed). A requester cannot ask for founder on their own account or on one of the same person. Two admins who share a verified channel cannot approve each other's requests. An unreadable link blocks approval for that party until an operator repairs the row. Requests expire after a day, and the founders are notified on request and on apply. Link and unlink write both staff rows in one transaction. The repository refuses `kind`, `founder`, `workload_id`, `active` and `linked_staff_ids` changes outside the audited service methods; links change only through the two-row write, which refuses a one-way link, and no inactive account gets the founder flag. The apply is serialised: the approver claims the request with a compare-and-set from pending to applying, writes the change, then sets applied; on failure it reverts to pending (nothing spent, no false approval). A stale second approver, or the loser of a race, finds the request no longer pending and applies nothing, so it cannot resurrect a link or founder flag after a later unlink or un-found. All checks (approver, last founder, founder rule) run again inside the serialised section, so two concurrent un-founds cannot leave zero founders. The in-memory store uses a process lock; a real store must hold a row lock or serialisable transaction over the staff rows and the request. Founder rule: once a founder row has ever existed (active or not), only an active founder may approve making or removing a founder, and the last active founder cannot be un-founded. Bootstrap exception, accepted: only while no founder row has ever existed may two different `platform_admin`s make the first one; that first founding is audited and is a Tier 3 operational step. An inactive or locked sole founder does not reopen it. There is no recovery path in this ADR: if every founder is inactive, reactivating one is the way back, and any dedicated recovery procedure (both `platform_admin`s plus a logged reason) needs its own ADR. Service token expiry is capped at the workload credential's expiry.
- Codes IDN-070 and IDN-071 stay internal; the audit detail carries a distinct sub-reason, and the gateway shows the plain text from `identity.errors.public_text`.

## Alternatives rejected
- Keep the open claim set and treat a missing `sid` as unknown: a token without a session id cannot be revoked per session; one forced re-login is cheaper.
- Single-admin changes with an alert only: an admin account takeover could link or promote silently before anyone reacts.

## Consequences
Consumers that must update (partner lane, gateway; Sam): the gateway token check calls `verify_staff_human_token` for staff routes and `verify_service_token` for service routes; any code reading claims must accept `kind` and `sid`; the gateway shows `public_text(code)` for IDN-070 to IDN-073 and never the code; the review-queue host reads links through `linked_staff_ids` only; an approval screen and the founder notice channel for `approve_staff_change` and the `notifier` hook; the authenticator builds `VerifiedWorkload` for service tokens. Contract edits, if any, are PLT-036. Plan: PLT-034.

## Supersedes
none
