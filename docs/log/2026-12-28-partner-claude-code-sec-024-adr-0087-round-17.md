# Session log: sec-024-adr-0087-round-17

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5.5 (advisor, two calls)
Plan IDs: SEC-024

Cross-lane: none (every file is on a shared path: docs/decisions/, docs/log/)

## Summary
Round 17 of ADR-0087 (status stays Proposed). Text only. It brings in the answer on the price of the way back of question 6 (D21): option A. When an honest co-Owner removed under D14 in error comes back, the earlier locks on Owner changes stay. It also closes the four Lows and two Nits of the review on Eldon's side of round 16, and the two Lows and two Nits of our own fix-check of round 16.
- The answer, as recorded at line 97 and in "Decided by":
  - the partner typed "A for all" at 18:03:09Z to a list whose row 4 was this question;
  - Eldon: approved on recommendation, on Eldon's general word of 2026-12-28. He did not answer the single question himself and can still change it.
  - The question as put named only the locks; the rest of option A follows from the record's own description of it.
- Option A's change list (47 items and the line 97 block) was applied. Option B is out of the rules and has one line under "Alternatives rejected".
- Low 1: ADR-0060 item 13 stands. The same-version replay that section 6 does not catch is recorded as a gap against it, open until settled before the build part of SEC-024. It is not superseded.
- Low 2: a kind (1) correction may finish an edited row, but it writes without re-signing, so the company stays closed.
- Low 3: a key or read error, or a check that overlaps an honest write, is not recorded as a mismatch; closes and reconciliation steps stay accepted, and what a close does on such an error is set before the build part. A false mismatch recorded anyway closes the company until Q-661 is decided.
- Low 4: such a company cannot be deleted through the writer either, an erasure request included.
- Nits: the history hash leaves out the same columns as the drift comparison; the `member_state` test covers deletions only; line 5 names rounds 14 to 17.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md, lines:
  - 5: authors of rounds 14 to 17.
  - 6: the answer, with both links.
  - 11, 195, 205, 229 and 259: Low 1.
  - 28: Nits (history hash and `member_state`).
  - 33: list A item (1) and the round 17 marker.
  - 36, 42, 48, 50, 51, 57, 59, 87, 97, 103, 105, 106, 109, 134, 136, 217 and 248: list A.
  - 97: the decided block.
  - 50, 51 and 114: option A in places list A missed (the general clause also covers "succeeds"; an old wrong recovery and a D22 lift after `remove_wrong_owner`).
  - 134 and 136: joins after list A.
  - 136 and 247: the Low 1 gap as an open point.
  - 195: Lows 2 to 4 and the `set_serving` Nit.
  - 217: round 17 tests and the `member_state` Nit.
  - 241: option B, not taken.
  - 259: Q-661 disposition.
- docs/log/2026-12-28-partner-claude-code-sec-024-adr-0087-round-17.md: this log.

## Decisions
- Founders' answer brought in: option A for D21, question 6 (the partner's own answer; Eldon's on recommendation, on his general word).
- No new design point. The Low 3 outcome is the one Q-984 (30)(f) already states; how the build tells a false alarm from a mismatch stays with the build part.

## Tokens or cost
Unknown.

## Next step
SEC-024:
- A check of the round 17 text by a model that wrote none of it.
- The coordinator updates Q-984 (24), (30)(a), (30)(f) and the Q-661 row, and records the Low 1 gap.
- The human line-by-line pass and both founders' acceptance.

## Round 18
Tool and model: claude-code / claude-opus-5.5 (advisor, two calls). Text only; status stays Proposed.

Closes the Medium and the two Lows of our own fix-check of round 17 (Claude Sonnet 5.6).
- Medium: a drift run that does not finish now has an outcome, on the refusing side. It records no mismatch, moves no epoch, raises an alert and is retried. A new writer step, `record_drift_run`, keeps the signed time of the last finished run; `bootstrap_owner` writes the first one. Once that time is older than the drift limit (or missing, not verified, or ahead of database time), the company is denied and the writer accepts only closes, reconciliation steps, `bump_epoch` and `record_drift_run`, with an alert. The next run that finishes ends it, with no founder. No number for the drift limit is decided; it is an open point (P5) for the build part, and while none is set the company is denied. Every claim that rested on the drift interval now names the limit too. Cost: an outage of the drift check or of what it needs, or runs that keep overlapping honest writes, for longer than the limit, denies every company it covers; an apply receipt refused for this reason fences the company like any refused receipt.
- Low (lines 36 and 97): a co-Owner restore that becomes `effective` leaves the earlier state as it was, freeze or none; rule 5 governs. Line 97 now also names the D22 lift case that line 36 had.
- Low (item 13): a `refused` row (added, changed or deleted) is named as not caught. Section 6 now says, table by table, where ADR-0060 item 13 is met and where it is not: not for `applied_approval`, `applied_revision`, `tenant_blueprint_roles`, `founder_pin_set` between acceptances, or the records the section does not name. These gaps are open and not superseded.

### Files touched (round 18)
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md, lines:
  - 5 and 33: authors and the round 18 marker.
  - 36 and 97: the restore Low.
  - 168, 195, 209, 217 and 247: the Medium (168: the new `record_drift_run` step).
  - 11, 136, 195, 205, 229, 247 and 259: the item 13 Low.
  - 259: a company denied only for unfinished drift runs is not a Q-661 case.
- docs/log/2026-12-28-partner-claude-code-sec-024-adr-0087-round-17.md: this part.

### Decisions (round 18)
No founder decision is written. Author additions: the outcome of a drift run that does not finish, and the item 13 list. Open: the number for the drift limit (P5).

### Next step (round 18)
SEC-024:
- A fix-check of round 18 by the same reader.
- The coordinator updates Q-984 (24), (30)(a), (30)(f), adds (30)(g) and updates the Q-661 row.
- The human line-by-line pass and both founders' acceptance.

## Round 19
Tool and model: claude-code / claude-opus-5.5 (advisor, two calls). Text only; status stays Proposed.

Closes the Medium and the three Nits of our own fix-check of round 18 (Claude Sonnet 5.6).
- Medium: a mismatch that a drift run has found is never dropped because the run stops early. It counts as found only when the comparison that shows it completed with no read error and no overlapping honest write. The run records it at once, before it checks further, so it fences the company like any other mismatch, also when the rest of the run fails or the rows are put back later. When the recording fails, `record_drift_run` writes a signed mark in place of the drift time. The mark denies the company at once and blocks a new time and `set_serving`. Only the recording of that mismatch clears it. If the mark cannot be written either, the company is denied once the drift limit passes, and the drift check keeps the finding. Residual: a run that dies before writing anything loses the finding. Said the same way in sections 5, 6, 9 and 10 (new tests: found then the run stops, found then rows put back then the run dies, recording fails).
- Nit (exceptions during the denial): `precheck_apply` and `record_apply` are accepted only on an `unreconciled` tenant (the reconciliation), so no apply starts while the company is denied. `bootstrap_owner` is added. `set_serving` is accepted only while no mark stands. The broken-signature list now also names `bump_epoch` and `record_drift_run`.
- Nit (`record_drift_run`): only the drift check's own service identity may call it, and a test refuses every other caller. The holder of that identity is a residual. The signed time or mark is added to the read and write grants of section 1 and to the deletion list of section 9. On item 13, an edit or deletion of it is detected. An older signed time put back is not detected and is listed as a gap.
- Nit (cost): during the denial, a deletion, its undo and its final step wait too. An engine outage counts, because a run needs the engine comparison to finish. A late apply receipt needs the two founders' reconciliation to reopen the company.

### Files touched (round 19)
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md, lines:
  - 5 and 33: the authors and the round 19 marker.
  - 19, 20 and 210: the grants and the deletion list.
  - 136 and 247: the open points (P5).
  - 168: who may call `record_drift_run`.
  - 186 and 187 (section 5), 195 (section 6), 209 (section 9) and 217 (section 10): the Medium and the Nits.
  - 259: the Q-661 parenthesis.
- docs/log/2026-12-28-partner-claude-code-sec-024-adr-0087-round-17.md: this part.

### Decisions (round 19)
No founder decision is written. Author additions, all on the refusing side: the found-mismatch rule, the mark, and the requirement that a run includes the engine comparison. Still open: the number for the drift limit, and where the time, the mark and the drift check's finding are kept (P5).

### Next step (round 19)
SEC-024:
- A fix-check of round 19.
- The coordinator updates Q-984 (24), (30)(a), (30)(f), adds (30)(g) and updates the Q-661 row, using the round 19 texts.
- The human line-by-line pass and both founders' acceptance.
