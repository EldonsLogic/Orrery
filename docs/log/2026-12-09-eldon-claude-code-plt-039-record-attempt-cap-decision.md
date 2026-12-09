# Session log: plt-039-record-attempt-cap-decision

Date: 2026-12-09
Author: eldon
Tool and model: claude-code
Plan IDs: PLT-039

## Summary
Recorded Eldon's decision on #508: keep the 300 per minute record-attempt cap per tenant and user, as a tunable setting.

## Files touched
- docs/log/2026-12-09-eldon-claude-code-plt-039-record-attempt-cap-decision.md: this record

## Decisions
- 2026-12-09, Eldon: keep the cap of 300 record attempts per minute per (tenant, subject), shared across meters. It stays tunable: PLT-006 and PLT-007 may expose it as a setting. Why: it bounds audit volume and no evidence favours another figure. Rejected: a different fixed figure now. Note: this settles the partner's open Low on the cap figure. Q-775 (does ADR-0076 item 18 cover fixture-only platform rows) is a different question and is not answered by this entry; PLT-039 stays blocked on it.

## Tokens or cost
Unknown.

## Next step
Sam approves #508 at the head after this log commit; Q-775 and Eldon's line-by-line still hold the merge.
