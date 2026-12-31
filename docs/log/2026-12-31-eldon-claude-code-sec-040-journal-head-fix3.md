# Session log: sec-040-journal-head-fix3

Date: 2026-12-31
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: SEC-040, SEC-024

## Summary
Fix round 3 for PR #1208 after the read by Claude Sonnet 5.6 at d2399414 (four Medium, five Low, three Info). Record only, no service code. All records stay Proposed, SEC-040 stays blocked.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: section 7, mainly 7.8 and 7.10
- docs/decisions/ADR-0184-abort-of-a-prepared-sink-entry.md: section 5, section 9, the note above the crash table
- docs/architecture/record-ownership.md: section 6.3; docs/open-questions.md: Q-1033

## What changed per finding
- M-1, M-2, L-4: one rule in 7.10 replaces the separate ones for the list, a retirement and a closed epoch. An account is settled when every job that counts has read up to the end of the restore, and at least one counts. A job can be retired only when the account is settled or the tenant was never restored. After an audit recovery the enrolments are written again inside that epoch (7.8 step 3).
- M-3: a run that starts late gets its head, which states the gap; the mark stays and an alert goes out. Money stops for it only after a restore.
- M-4: ADR-0184 says which rule holds for a copied attempt id, and what is asked of the partner for ADR-0185.
- L-1: `pending` is set only together with a raised epoch and the kind. L-2: heads set aside are read from the statements outside the store. L-3: the connector contract has to say how a provider shows a time it no longer keeps. L-5: at most one of the three named people can be barred.
- After the read at af3bd66f (PASS, seven Low), words only: when a closed epoch is judged and for which accounts (7.10), the general sentence in ADR-0184 section 6, one clause each in 7.1, 7.6 and record-ownership.md 6.2. The other Lows are listed in the PR text for the build PR.

## Decisions
- A provider that no longer shows the lost days (7.13 point 6, Q-1033 (5)): taken by Eldon's coordinator on his general word, not read by him ([comment](https://github.com/EldonsLogic/Orrery/pull/1208#issuecomment-8239014482)). The partner's answer is open.

## Checks
- The rules of 7.10 were run in a small model outside the repo: every order of two to five of restore, audit recovery, run with a gap, `abandon`, retirement and late enrolment. No order opened money over time that was never read, and with a full provider history none got stuck. The model has one account and does not cover signatures or the people who approve.
- The values of 7.14 did not change and were read back from the text again.

## Tokens or cost
Unknown.

## Next step
A read of the new head by a different model (RULES 42), then the partner's answers.
