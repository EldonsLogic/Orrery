# Session log: sec-024-owner-recovery-answers

Date: 2026-12-27
Author: partner
Tool and model: claude-code / opus-5.5 (advisor, two calls)
Plan IDs: SEC-024

Cross-lane: none (every file is on a shared path: docs/decisions/, docs/security/, docs/open-questions.md, docs/log/)

## Summary
Round 8 of ADR-0087 (status stays Proposed): writes both founders' answers of 2026-12-26 to the three questions on the Owner freeze and the way back as D19 to D21, and closes the points owed from the read on Eldon's side at 1305b3df and from our own fix-check of that head. Text only.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md: new block "third set" (D19 Owner changes frozen from the first accepted recovery until one succeeds, no time limit; D20 the same after a wrong Owner is removed; D21 a real Owner whose role was taken away comes back through an `owner_gone` recovery that writes the Owner assignment back at completion). The Owner freeze of rule 5 rewritten once: every recovery case, ends only when a recovery becomes `effective`, derived from `owner_recovery`, re-keying works again between tries, cost stated. Rule 1, rule 2 (new fields `restore_owner`, `restore_finding_hash`), rule 5 columns, `complete_recovery`, D9, D14, D15, attack lines, what stays open, step 5, section 3a test, section 8, the tests of section 10, P6 and P8 brought into line. A repeat may change the recovery case (written, not read in).
- docs/open-questions.md: Q-984 (20) and (22) ANSWERED, (14) sentence repaired, new (24) for the founders (how a freeze ends after a mistaken recovery).
- docs/security/data-retention.md: trials in the D17 sentence marked as the author's reading.
- docs/log/2026-12-27-partner-claude-code-sec-024-owner-recovery-answers.md: this log.

## Decisions
- None new. Writes the partner's answers of 2026-12-26 16:17:36Z ("accept as recommended for the opened cards") and 23:06:56Z ("yes for all as recommended", card 3, which replaces the 14-day limit), and Eldon's "Yes to all 8" of about 23:24Z (row 1 of the table on #950). Text beyond what the founders were shown is marked "author addition" or "author's reading".

## Tokens or cost
Unknown.

## Next step
Owed before Accepted: the founders' answer to Q-984 (24); a fresh RULES 42 read of the final text and Eldon's line-by-line read (Tier 3). The Low on ADR-0040 item 17 (trials under "both founders decided") is outside this round's paths and stays open.
