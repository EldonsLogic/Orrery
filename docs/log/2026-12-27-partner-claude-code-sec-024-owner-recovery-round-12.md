# Session log: sec-024-owner-recovery-round-12

Date: 2026-12-27
Author: partner
Tool and model: claude-code / opus-5.5 (advisor, two calls)
Plan IDs: SEC-024

Cross-lane: none (every file is on a shared path: docs/decisions/, docs/open-questions.md, docs/log/)

## Summary
Round 12 of ADR-0087 (status stays Proposed). Text only. It does two things: it writes in both founders' answers of 2026-12-27 evening to the six questions on D22, and it closes the Medium and three Lows of the read on Eldon's side at c5ed2da3 plus our fix-check notes N1 to N3.
- Answers. Questions 1, 4 and 5 (Q-984 (25), (28), (29)) are answered alike, A, by both founders:
  - both founders name the two staff in advance, and nobody who belongs to the company, objected or took part in the mistake may sign;
  - any founder may cancel a lift;
  - a mistaken `remove_wrong_owner` ends only through a new recovery.
  Questions 2, 3 and 6 (Q-984 (26), (27) and the second question of (24)) stay open, because the founders' answers differ. The text stays strict on all three. Q-984 records both answers and Eldon's risk note on 6. Eldon saw a short card for each question, not the text.
- M1: every lift step survives a restore. The accepted call, the notice confirmation, every close and the completion are each a versioned writer step with a history row and a sink entry, as for a recovery. A `superseded` close shares the step of the recovery that closes the lift. An objection or a cancel is accepted after the epoch moved. Once Q-661 allows it, reconciliation writes a lost close back with its `closed_by`, which the audit record now names. Safety does not depend on that: the lift's epoch no longer matches, so it never completes, and the proof hash of a lift closed under an older epoch is spent. Section 5 says recovery and lift steps are such commits.
- L1: "until complete" is quoted as Eldon's words, with the partner's "no, with no time limit".
- L2: the impostor's repeated objection, or no working contact, is named as the cost of the strict side.
- L3: a founder's cancel now also refuses the same proof hash.
- N1: a comparison the writer cannot compute counts as a match. This covers a binding row, `recovered_subject_hmac` and objector entries.
- N2: the writer keeps one entry per recovery objection (`objector_subject_hmacs`). The entry is the objector's `subject_hmac`, or the mark `not_bound`. It refuses a lift when entries are missing, for example after a restore, or when a named Owner has no binding row.
- N3: the missing-binding refusal is stated for every case of the named row, with the real exit: while another Owner works, an `owner_gone` recovery in which that Owner is the person asking.
- Staff pins: staff entries in the founder pin set are a separate kind, with no founder id, and are never founder evidence. Shared keys or accounts make the set refuse. A set without staff entries refuses only `lift_freeze`. This is the author's reading.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md: the following lines.
  - 6 and 33: the decision and round markers.
  - 35: staff entries in the pin set.
  - 40 and 42: `objector_subject_hmacs`.
  - 50: the freeze holds until the staff are named.
  - 97, 99 and 101: D21, the new answers and the D22 head.
  - 103, 106 to 109, 111, 113 and 114: D22.
  - 134: the attack path on an honest co-Owner. 136: What stays open. 185: the high-water mark. 246: P6.
- docs/decisions/INDEX.md: the ADR-0087 row now says D6 to D22.
- docs/open-questions.md: row Q-984 only (the header, the second question of (24), and (25) to (29)).
- docs/log/2026-12-27-partner-claude-code-sec-024-owner-recovery-round-12.md: this log.

## Decisions
- No new decision by the author. The founders' answers are quoted with links. Every addition is marked as an author addition or as the author's reading, and fails closed. Two of them are open for the founders to change: the staff sitting in the founder pin set, and the founders and stand-ins staying excluded although Eldon's card did not name them.

## Tokens or cost
Unknown.

## Next step
1. A fix-check of round 12 by the reviewer model of the round 11 read.
2. Eldon's line-by-line read (Tier 3).
3. The founders agree on Q-984 (26), (27) and the second question of (24), then name the two staff of D22.
