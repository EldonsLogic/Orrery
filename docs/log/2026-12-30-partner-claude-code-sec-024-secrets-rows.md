# Session log: sec-024-secrets-rows

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author; sub-agent of the coordinator). Two advisor calls (first round); two more in fix round 1.
Plan IDs: SEC-024

## Summary
The secrets-management rows and threat-model rows that ADR-0087 (regional role-assignment store) requires before implementation, written from the accepted text. Text only; nothing is built, and no decision of ADR-0087 changes.

## Files touched
- `docs/security/secrets-management.md`:
  - New rows `S31` to `S48`, with proposed ids that the coordinator allocates, as for `S25` to `S30`: read-signing key, per-instance read keys, revocation-list signer, snapshot-signing key, history-anchor key, sink writer credential, apply-receipt key, adapter response-signing key, the per-tenant envelope key as the store uses it, blind-index key, subject-HMAC key, founder pin-set keys, the staff keys pinned for `lift_freeze`, three store database credentials, the staff-access log writer, and the legal-hold signing key. `S42`, `S47` and `S48` go beyond the ADR-0087 Consequences list and say so.
  - A note below the table says what "Not decided", "Never" and "author reading" mean.
  - `S22` no longer names the assignment database.
  - `S28`: section 8 and the Consequences of ADR-0087 disagree on how decrypt is held (a standing key policy or a time-boxed grant). The row keeps its stricter non-standing wording, names the contradiction, and leaves the choice to the founders.
  - `S10b` points to `S39`: ADR-0087 section 9 names the store's envelope key `S10b`.
  - `S30`: the read and snapshot services also verify; the leaked case is added.
- `docs/security/threat-model.md`: new rows T61 (identity binding) and T62 (external high-water mark). T53 names the store; the re-rate stays open.
- `docs/security/regional-role-assignment-store-security-review.md`: the residual-risk status clause only.

## Decisions
- None made. Still open for the founders: whether `assignment-audit-key` decrypt is a key-policy permission or a time-boxed grant (ADR-0087 section 8 against its Consequences), and every value marked "Not decided".

## Fix round 1
Review 6553645309 (Claude Sonnet 5.5, a different model from the author) found 1 Medium and 6 Low. Each was checked against ADR-0087, ADR-0038 and ADR-0131 before any change; all seven are fixed as text, and nothing new is decided. Author: Claude Opus 5.5, two advisor calls.
- Medium: `S44` to `S46` now rotate at least as often as `S22`, with the same dual-slot cutover, because `S22` covered this database until this PR; a longer period is a Tier 3 change both founders accept. SEC2-026 lists them. The note under the table says that ADR-0038 item 7 (staff departure or suspected leak) and SEC2-027 apply to every row `S31` to `S48`, whatever "Not decided" says.
- `S44`: the drift check's identity and grants are Not decided (ADR-0087 Open before the build, item 2); the row gives it nothing.
- `S32`: "memory only" is marked author reading. `S40`: "different per tenant and never shared" is marked author reading (the ADR says it of the subject-HMAC key). T62: only the anchored head is signed with `S35` by the ADR; the rest is author reading.
- `S39` rotates as `S10b`; `S10b` Readers names the store's use, with the services other than `assignment-write` Not decided.
- `S42`, `S43`: personal signing keys of people, never in `SecretStore` (author reading).
- `S28` cites ADR-0131 (Proposed) on two keys; T53 lists the store's own controls (rating and re-rate unchanged); the note says the trial-record signer (ADR-0087 section 9, open P7) gets a row before any code.

## Tokens or cost
Unknown.

## Next step
SEC-024: a read by a different model, then the ADR-0038 item 16 and residual risk 4 entries for the new shared readers, and the points open before the build (ADR-0087 section 2).
