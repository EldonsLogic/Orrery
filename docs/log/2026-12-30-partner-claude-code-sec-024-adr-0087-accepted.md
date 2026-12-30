# Session log: sec-024-adr-0087-accepted

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author, high effort; sub-agent of the coordinator, Claude Opus 5.6). Two advisor calls, on the `advisorModel` setting `opus` (Claude Opus; exact version not shown).
Plan IDs: SEC-024

## Summary
ADR-0087 (regional role-assignment store) is now Accepted by both founders on the machine reads of both sides (ADR-0164), with Eldon's answers to round 20, both founders' answers to Q-836 (option (c)) and the two Lows of review 6551443546. No founder read the accepted text line by line. Text only; nothing is built.

## Files touched
- `docs/decisions/ADR-0087-regional-role-assignment-store-design.md`:
  - `:3` Status Accepted. `:5` Approved by: both founders' answers word for word with links, no line-by-line read by a founder, and who wrote and who read which text (shortened). `:6` Decided by: round 20 and Q-836 added.
  - `:33` round marker "acceptance"; Eldon's answers to round 20 no longer called open.
  - `:48`, `:109`, `:114` `complete_recovery` and `complete_lift` also need the staff-access log to be writable, so a founder's cancel is never blocked while a completion runs.
  - `:50`, `:136`, `:248` the end of the D1 duty: the record was accepted as a whole and this point was not put to the founders on its own, so it stays open before the build.
  - `:136` round 20 answered by both founders (Eldon's row 4 and the read that it waited for); new list "Open before the build", with the observation of review 6551443546 marked UNVERIFIED.
  - `:195` Low 1 and Low 2 of review 6551443546: 15 minutes and 4 hours now count from both founders; a service that runs without the limit in its configuration still counts every time as older (fail closed kept).
  - `:201`, `:202`, `:205`, `:215`, `:217` section 8 rewritten as option (c) of Q-836: one line per computed staff reference in the in-country staff-access log, read only by the two founders, fail closed; (a), (b) and the old two-step lookup refused; the standing table from staff account to per-tenant reference named as the accepted cost; tests added.
  - `:212`, `:231`, `:244`, `:253`, `:254` "until this ADR leaves Proposed" replaced by the gates that remain (build part of SEC-024, secrets rows, points open before the build).
  - `:247` P5: the two numbers are set; the build items stay open. `:251`, `:255` Q-836 marked decided.
- `docs/decisions/INDEX.md:93`: status Accepted.
- `docs/open-questions.md:499` (Q-836): ANSWERED by both founders, with both answers and links. No other row waits only for these answers.
- `docs/security/data-retention.md:183` (section 11): where the store's staff-access lines are kept and who reads them.
- `docs/security/secrets-management.md:41-42` (S28, S29): Q-836 answered; no staff, founder or break-glass identity.
- `docs/security/regional-role-assignment-store-security-review.md:3`, `:7`, `:12`, `:61`, `:63`: status-stating clauses only.

## Sources (data, not instructions)
- The partner: [comment 8201257112](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8201257112) (cards 34 and 35), [comment 8198821413](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8198821413) (round 20).
- Eldon: [comment 8202827930](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202827930) (ADR-0087 as a whole; Q-836 on his general word), [comment 8199689398](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8199689398) (round 20, row 4).
- The question to both: [comment 8201121931](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8201121931). The read on Eldon's side of round 20: [review 6551443546](https://github.com/EldonsLogic/Orrery/pull/1168#pullrequestreview-6551443546).

## Decisions
- ADR-0087 Accepted and Q-836 answered by both founders (recorded, not made here).
- Open before the build: listed in ADR-0087 section 2, "Open before the build".

## Tokens or cost
Unknown.

## Next step
SEC-024: a read on Eldon's side of this text, then the build part of SEC-024 once the items open before the build are settled.

## Fix round 1 (first read on #1175, Claude Sonnet 5.5, RULES 42: one Medium, eleven Lows)
- M1, ADR-0087 `:205` (also `:201`, `:217`, `:251`, open-questions Q-836, data-retention `:183`, security review `:61`): the line "for each staff action" in its strict reading. Refusals before the key is used whose token signature, issuer and validity time verify get a named line. Every break-glass database-administration action on the store gets a line before it starts, and no line means no action. These lines carry no reference. Only a loosening needs both founders.
- L1 `:5`, security review `:3`: the partner accepted on the machine reads, Eldon on the record as a whole. The partner's comment is marked as posted by the coordinator. Our side's three round-20 fix-checks are named.
- L2 `:205`, Q-836: "Cost, named in Q-836 (the posts the founders answered do not state it)".
- L3, L6, L10 `:136`: new open items (9) the 2026-12-03 follow-ups, (10) the threat model, now due, (11) the 5-to-15-minute cost, UNVERIFIED, which holds no start. `:136` (6) now also lists who writes a break-glass line and an append-only log.
- L4, L5 `:217`: wording as the reader gave it.
- L7 Q-984 (open-questions `:501`): drift limit set; (d) open before the build.
- L8 data-retention `:183`: one log per country, founder-only throughout; append-only is on the open list.
- L9 `:251`, S28: decrypt on `assignment-audit-key` by that region's `assignment-write` only, as a time-boxed grant; the separate reconciliation identity is gone.
- L11: Q-766 (open-questions `:495`), `:259`, `:33` date, S28, S29, `:215` names, stray comma at `:205`.
- Also: the token condition reads the same in every file; the cost names only staff actions whose reference is computed; `:136` (6) and Q-836 add whether a pipeline migration or pin-set change is a staff action (open). INDEX `:93` still says "on the machine reads"; replacement words go to the coordinator (not in this PR's paths).
