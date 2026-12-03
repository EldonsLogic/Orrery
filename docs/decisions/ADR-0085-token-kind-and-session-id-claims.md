# ADR-0085: Access tokens carry `kind` and `sid`; staff changes use dual control

Status: Proposed
Owner: eldon
Approved by: pending

## Context
PLT-034 (PR 473, line-by-line review item 25) adds two claims to every access token and tightens who may change restricted staff fields. Consumers outside the identity library read tokens, so the change needs a record.

## Decision
- Every access token carries `kind` (`human` or `service`; `agent` is refused until agent run tokens exist, Q-150) and `sid`, a stable session id that survives refresh rotation and differs per sign-in. Both are required: a token without a non-empty `sid`, or with an unknown `kind`, is refused at encode and decode. Customer tokens are always `human`.
- The claim set is closed, so tokens issued before this change fail decode. **Release note: every live session ends at deploy; people sign in again once.** Refresh records without a session id are refused (IDN-020) for the same reason.
- Staff routes verify with `verify_staff_human_token`; services verify with `verify_service_token`. `verify_staff_token` accepts either and is not for gateway routes.
- Service tokens come from a verified-workload object (id, issuer, expiry) checked against the account's registered workload and the trusted issuers; each issue is audited with the workload id.
- Staff link, unlink and founder changes need a second approver (a different `platform_admin` or an active founder, never a party to the change), expire after a day, and the founders are notified on request and on apply. Link and unlink write both staff rows in one transaction. The repository refuses `kind`, `founder` and `workload_id` changes outside the audited service methods. A change is applied first and the request is marked applied only afterwards, so a failed apply leaves it pending (nothing spent, no false approval). Founder rule: once any active founder exists, only a founder may approve a new founder (two ordinary `platform_admin`s cannot), and the last active founder cannot be un-founded. Bootstrap exception, accepted: while no founder exists, two different `platform_admin`s may make the first one, because someone must start the chain; that first founding is audited and is a Tier 3 operational step. Service token expiry is capped at the workload credential's expiry.
- Codes IDN-070 and IDN-071 stay internal; the audit detail carries a distinct sub-reason, and the gateway shows the plain text from `identity.errors.public_text`.

## Alternatives rejected
- Keep the open claim set and treat a missing `sid` as unknown: a token without a session id cannot be revoked per session; one forced re-login is cheaper.
- Single-admin changes with an alert only: an admin account takeover could link or promote silently before anyone reacts.

## Consequences
Consumers that must update (partner lane, gateway; Sam): the gateway token check calls `verify_staff_human_token` for staff routes and `verify_service_token` for service routes; any code reading claims must accept `kind` and `sid`; the gateway shows `public_text(code)` for IDN-070 to IDN-073 and never the code; the review-queue host reads links through `linked_staff_ids` only; an approval screen and the founder notice channel for `approve_staff_change` and the `notifier` hook; the authenticator builds `VerifiedWorkload` for service tokens. Contract edits, if any, are PLT-036. Plan: PLT-034.

## Supersedes
none
