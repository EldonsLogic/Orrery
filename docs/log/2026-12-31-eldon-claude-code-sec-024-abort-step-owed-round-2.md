# Session log: sec-024-abort-step-owed-round-2

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: SEC-024, SEC-040

## Summary
Second round of PR #1227 after the read by Claude Sonnet 5.6 (approve, RULES 42 PASS, two Lows). The seven places of ADR-0184 that could be read in two ways now have the strict reading each. Text only; every record stays Proposed.

## Files touched
- `docs/decisions/ADR-0184`: 1.3, 2.5, 2.6, 3.9, section 5, and what follows from them in sections 6, 8, 9, Consequences and Supersedes.
- `docs/decisions/ADR-0092` 7.10, 7.12, 7.15: "has been settled at some moment in this epoch".
- `docs/decisions/ADR-0185` (Proposed, the partner's record): the naming rule, 1.9, Consequences and one Supersedes row no longer say that ADR-0184 lacks these points.
- `docs/decisions/ADR-0190` (Proposed): the partner's answers to point 8 and to naming the link, and its row in `INDEX.md`.
- `docs/open-questions.md`: new Q-1041.

## Decisions
None by a founder; no founder has said yes to the new wording. The author's choices, for the review:
- "Does not verify" and "cannot be checked" are apart: a key that was never the store's means the first, a missing public half of the store's own key the second. Otherwise a false line with an invented key could never be named, and its company would stay closed for good.
- A false entry also counts against the company whose attempt id it copies.
- `set_serving` also refuses while the log still accepts the old writer credential, because a stolen one works for as long as the log takes it. A host that cannot show which credentials it accepts cannot be used.
- The hash of a named entry is SHA-256.
- A false tombstone with no confirm is a false entry like any other; with a confirm that stands, the company waits for Q-661.

## Open
- Q-1041, both founders: a false line that belongs to no company closes the whole country (holds until answered), or raises an alarm only.
- Who erases log entries of a deleted company, how, after what time, and the form of the record (ADR-0184 1.3).
- `contracts/engine-adapter.md` still calls given answers of the partner owed; another pull request holds that file.

## Checked
Docs, hygiene, lanes, plan independence, task trail and secret checks. No code, so no code suite.

## Tokens or cost
Unknown.

## Next step
SEC-024: a re-read of this round by a different model, then the partner's side, whose record ADR-0185 is touched.
