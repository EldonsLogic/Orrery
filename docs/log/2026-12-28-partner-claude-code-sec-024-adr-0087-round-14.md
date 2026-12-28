# Session log: sec-024-adr-0087-round-14

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5.5 (advisor, two calls)
Plan IDs: SEC-024

Cross-lane: none (every file is on a shared path: docs/decisions/, docs/log/)

## Summary
Round 14 of ADR-0087 (status stays Proposed). Text only. It closes the findings of the whole-text read of e0029b57c by Claude Sonnet 5.5: four Mediums, eight Lows, the Nit and known point (a). One founders' question that the read raised is written as open, not answered.
- M1: the D1 duty (a repeat after an objection) now ends. It ends when a recovery that names the closed row becomes effective. After that, the first objection to the next recovery stops it again. A record that names a closed row while no duty holds is refused. This is the author's reading; both founders confirm it at the acceptance.
- M2 and known point (b): open for both founders. The question is what the D21 way back of an honest co-Owner costs: option A or option B, each with its cost. Until both founders answer, the rule 6 exception for that way back is not used. This is the fail-closed side and chooses neither option.
- M3: the reconciliation correction is now one method, `correct_store`. It has:
  - two founder signatures, with the purpose word `correction`;
  - two kinds;
  - its own checks, audit and tests.

  Kind 2 stays refused until Q-661 is decided. The ADR-0060 supersession sentence names the method.
- M4: the notice list is built from the stored Owner and admin rows at the version of the accepted call, not from the effective set. Two people are left off: the Owner under recovery and the person recovered.
- L1 to L8, the Nit and (a): fixed as listed in the files below. L2 (a living founder who has lost every key) is recorded under P8 as open, with three options.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md, lines:
  - 5: what is still owed.
  - 6: L1.
  - 19: L4.
  - 32 and 48: L3.
  - 33: round marker and M3.
  - 35: heading.
  - 39: Nit.
  - 40: L6.
  - 42: M1 (a late `closed_by` change) and M4.
  - 46: M4, and the new open contact case.
  - 50: M1, the M2 wording, and `correct_store` kind 1 under an open recovery and the freeze.
  - 51: M1, and the M2 open point.
  - 52 and 168: the exceptions for binding writes.
  - 57: M2.
  - 58: M1 and L8.
  - 60: L3.
  - 97: (a), and the M2 open question with options A and B.
  - 99, 101, 107, 108 and 113: L1.
  - 108: M3.
  - 134: (a) and M2.
  - 136: what stays open.
  - 166, 168, 171 and 172: M3 writers and a test.
  - 187 and 188: M3 method.
  - 205: M3.
  - 215: L5.
  - 217: round 14 tests and conditional tests.
  - 246: L5.
  - 247: L1, (a) and the open points.
  - 249: L2.
  - 254: L1.
  - 258: M3 supersession.
- docs/log/2026-12-28-partner-claude-code-sec-024-adr-0087-round-14.md: this log.

## Decisions
- No founder decision is written. The end of the D1 duty, the `correct_store` design and the reading of section 3a on a new invitation's `memberRef` are marked as the author's. Four points go to both founders:
  - the price of the D21 way back (A or B);
  - a founder who has lost every key;
  - who must be told when a stored Owner or admin has no working contact;
  - confirmation of the D1 reading.

## Tokens or cost
Unknown.

## Next step
SEC-024:
- Both founders answer option A or B, and the coordinator carries the three open points into Q-984.
- A read of the whole text by a model that wrote none of it.
- The human line-by-line pass.
- Both founders' acceptance.

## Round 15
Tool and model: claude-code / claude-opus-5.5 (advisor, two calls). Text only; status stays Proposed.

Closes the findings of the whole-text read of 39a29974f by Claude Sonnet 5.6: three Mediums (A1 to A3), seven Lows (B1 to B7) and six Nits. B8 is text for Q-984, which the coordinator appends; this branch does not edit open-questions.
- A1: a `wrong_owner` recovery is accepted only while the wrong recovery it names is still the tenant's latest effective one, so an Owner who came back through a later recovery is never removed by naming the old one. In a D21 recovery, a person bound to the target seat is told and may object.
- A2: line 97 states the cost of option A and option B in plain words, with equal care. It also says which ways remain to remove a person put back wrongly. The choice stays open.
- A3: the writer-signed hash now also covers every recovery and lift row that is not refused, `tenant_state` and `bootstrap_marker`, and each member's signed set covers `member_state`. The writer checks it before deciding, the read service before every reply, and the drift check on every run. A mismatch fails closed: the tenant becomes unreconciled. What it cannot cover is named.
- B1 to B7 and the Nits: fixed in place; B7 (the abort of a prepared sink entry) is written as open, to be designed in a new ADR before any code of the build part of SEC-024, failing closed until then.

### Files touched (round 15)
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md, lines:
  - 5: the owed read.
  - 19 and 195: A3.
  - 20: B6.
  - 28: A3 (history column).
  - 32 and 168: `bump_epoch` callers.
  - 33: round marker.
  - 42: Nit (`key_leaked` objector).
  - 46: B5 and A1 (D21 notice list).
  - 50: B1, B3, N4 and N5.
  - 51 and 59: A1 and N5.
  - 52, 171, 172 and 188: B3.
  - 72 and 87: B4.
  - 97: A1 (D21) and A2.
  - 136, 185, 246 and 258: B7.
  - 146: B4.
  - 163: Nit.
  - 187, 188 and 199: B2.
  - 188: N6.
  - 215: B5.
  - 217: B1, B3 and the round 15 tests.
- docs/log/2026-12-28-partner-claude-code-sec-024-adr-0087-round-14.md: this part.

### Decisions (round 15)
No founder decision is written, and option A or B is not chosen. How a co-Owner restore counts for the A1 rule follows the founders' answer: it counts under B and not under A, each safe under its option.

### Next step (round 15)
SEC-024:
- A fix-check of round 15 by the same reader.
- Both founders answer option A or B; the coordinator appends the Q-984 text.
- The human line-by-line pass and both founders' acceptance, including whether the whole-text read at 39a29974f counts (line 5).

## Round 16
Tool and model: claude-code / claude-opus-5.5 (advisor, two calls). Text only; status stays Proposed.

Closes what the fix-check of round 15 by Claude Sonnet 5.6 left open: A3 with its two Mediums and its Low, and two Nits. The Low on option A's change list is fixed in that list, which is not part of the record.
- A3 (a): `set_serving` never re-signs over a broken signature. It runs the drift check's verification itself and is refused unless the tenant's signed set and every member's signed row set verify, every row equals its last history hash, and the store, sink and export comparison is clean. No step of the record repairs an edited row, so such a company stays denied until Q-661 is decided (fails closed).
- A3 (b): an honest `bump_epoch` verifies the signature first and re-signs it at the new epoch. A signature mismatch, or a head mismatch outside startup, failover and restore, found on a company that is already unreconciled is audited and reported, but does not move the epoch again, so the founders' signatures do not go stale.
- A3 (c): `member_state` rows are in the tenant's signed set and in the history hashes, deletions included. A row last written by a step with no history row is checked by the signature alone. A step that re-signs a member's row set, `rebind_subject` included, first verifies it. The writer and the drift check verify member sets too, and a broken member set fences the whole tenant.
- The "not covered" list is corrected: a same-version replay of the state before any step with no history row (`rebind_subject` included) is not caught.
- Nits: the write-back tests say "once Q-661 allows kind (2)". Option B's cost names its rare exception.

### Files touched (round 16)
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md, lines:
  - 28, 171 and 195: A3 (c).
  - 32, 168, 186 and 195: A3 (b).
  - 187, 188, 195 and 258: A3 (a).
  - 33: round marker.
  - 97: Nit (option B; the rare exception covers both cases).
  - 188 and 217: Nit (write-back tests) and the round 16 tests.
- docs/log/2026-12-28-partner-claude-code-sec-024-adr-0087-round-14.md: this part.

### Decisions (round 16)
No founder decision is written, and option A or B is not chosen. Author's reading: the repair of a company whose signed rows were edited outside the writer belongs to Q-661.

### Next step (round 16)
SEC-024:
- A fix-check of round 16 by the same reader.
- Both founders answer option A or B; the coordinator appends the Q-984 text.
- The human line-by-line pass and both founders' acceptance.
