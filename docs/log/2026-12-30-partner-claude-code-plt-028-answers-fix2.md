# Session log: plt-028-answers-fix2

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Fix round 2 of 2 (the last) on #1178 (the answers to Q-913 to Q-917 in the gateway audit spool). Built the stricter side of points A and C that Eldon's side asked for (PR #950, comment 8206294982, about #1178), marked point B as open in the spec, and closed N1 of the fix-check after round 1. N2 is a wiring line in the README. L2 stays a card for both founders. Builder sub-agent of the coordinator; two advisor calls.

## Files touched
- services/gateway/spool/buffer.py: a sign-in whose record is too large meets the limits, the window, the stopping and the failed states exactly as a normal sign-in at that moment: 429 when that one gets it, otherwise served, counted and paged; under `key_missing` a served one now pages too (A). An ordinary record that no placeholder fits is still counted before the limits.
- services/gateway/spool/security.py: the docstring of the TX12 fitting names the N1 rule (no behaviour of its own; `rows.fit_texts` is shared).
- services/gateway/spool/signin.py: the docstring of `record_signin` says the same (the line PR #1180 also changes).
- services/gateway/spool/store.py: `_shape_fault` judges types only (an answer that cannot be read is no answer, Q-917 (3) (b)); an answer that can be read but holds impossible values (head below watermark, a number out of range, a chain not of 32 bytes) stops write-through again as on `main`, with the same marker and page (C).
- services/gateway/spool/rows.py: `fit_texts` replaces a text only when its JSON value is longer than the placeholder's or it cannot be written, and an identity text only when it is the cause, our reading (P): longer than every value that is not text (N1).
- services/gateway/tests/test_plt_028_audit_spool_answers_fix2.py: new (a table of every file state and every limit reason, one invented, comparing a normal, a fitted and an unfitted sign-in; store answers at start, in the retry, for a new file; the fitting rules).
- Older tests changed: answers (head below watermark now stops; conformance also asserts `_sound`), answers_fix1 (a fitted sign-in over a limit now gets 429), slice2b4 (the `store_checkpoint_malformed` case is back; the malformed test split into unreadable and impossible).
- docs/specs/gateway-audit-spool.md (1, the 4.1 table, 6.7), services/gateway/spool/README.md (conditions 1, 4, 14), docs/runbooks/gateway-audit-spool-markers.md (two pages).

## Decisions
- None by this session. Readings marked (P): where the line between unreadable and impossible falls (a chain of the wrong length is readable; one field of the wrong type makes the answer unreadable); when an identity text is the cause.
- Open for both founders: point B (the 429 before sign-in), L2, the partner's own yes to Q-917 (3) (b), and Eldon's answer on A and C.

## Tokens or cost
Unknown.

## Next step
Fix-check by the reviewer model; whatever is left Medium goes to both founders (no third round).
