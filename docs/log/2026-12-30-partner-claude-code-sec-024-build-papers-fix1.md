# Session log: sec-024-build-papers, fix round 1

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author, high effort as configured; sub-agent of the partner's coordinator). Two advisor calls.
Plan IDs: SEC-024

## Summary
Fix round 1 of 2 on the PR that adds ADR-0185 and the key-service paper check. It answers our first read (review 6554039346: 1 High, 12 Medium, 5 Low as listed) and, where it overlaps or adds, the read on Eldon's side (review 6554056567). Each claim was checked against ADR-0087, ADR-0060, ADR-0038, ADR-0040, the secrets rows of #1179, the pinned engine source and the vendor pages before it was followed, except one point of the read on Eldon's side whose evidence was not available to this session. Text only.

## Files touched
- `docs/decisions/ADR-0185-direct-changes-and-the-drift-checks-own-identity.md`: Decision 1 rewritten around one comparison.
  - The sink is read first, then the store, then the sink entry at the store's own `step_seq`.
  - Three kinds of sink entry (step, fence, head). The sink refuses a repeated, lower or skipped step entry, one that does not build on its newest confirmed entry, and a second prepared one. No step re-signs without a prepared entry.
  - The writer, its startup, `set_serving` and the drift run all use that comparison.
  - A found replay is fenced without a re-sign. `set_serving` is refused on any difference, as ADR-0087:187 has it, so a restore that lost any step waits for Q-661.
  - A hold replaces the timed denial during a sink outage.
  - A case table, one line per case.
  - Decision 2: per-tenant reads by the fourth role (column list, no `founder_pin_set`), the rebuild kept and run by the writer, a keyed digest for the engine comparison, a journal checked by the writer.
  - Decision 3: one line per break-glass statement and an end line; the count export removed; the pin-set acceptance as a second witness.
  - Decision 4: aligned with the rows S28 to S52 of #1179.
  - Supersedes: every change with its line, stricter or "not shown to be stricter".
- `docs/security/sec-024-key-services-paper-check.md`:
  - Rows 3 and 6b answered from the cited pages.
  - Azure backup, administrators who can grant decrypt, and ADR-0129 and ADR-0131.
  - The scheduler lists of the pinned engine and our app.
  - Section 2a: what our side asks of the adapter contract (a stop at denial that needs no sync, the e-invoice drain exempt).
- `docs/decisions/INDEX.md`: the ADR-0185 line follows the new text.

## Decisions
- None taken. ADR-0185 stays Proposed. It waits for both founders on questions 3 and 4 of comment 8205387132. A program reading counts from the staff-access log is left as a question, with "no" recommended.

## Notes
- The brief counted two Highs, twelve Mediums and four Lows. The posted read has one High, twelve Mediums and five Lows. Its header says "1 High, 11 Medium, 6 Low". All eighteen items were handled. The High of the read on Eldon's side matches our Medium 3.
- #1179 was checked against ADR-0087:179 on the readers of S39 (`assignment-read` and `assignment-snapshot`, author reading). #1179 holds there.
- Google: "AAD is not logged by Cloud Audit Logs" (https://cloud.google.com/kms/docs/additional-authenticated-data, accessed 2026-12-30). So ADR-0087:251's tenant in the KMS log is not met on Google.
- Azure: "There is no mechanism in Azure Key Vault to revoke or invalidate a previously created backup blob" (https://learn.microsoft.com/en-us/azure/key-vault/general/backup, accessed 2026-12-30).

## Tokens or cost
Unknown.

## Next step
- Fix-check of this round by the same reviewing model.
- Eldon's side: ADR-0184 (prepared entries of steps with no version and of the drift row) and the asks of paper check section 2a.
- Founders: questions 3 and 4.
