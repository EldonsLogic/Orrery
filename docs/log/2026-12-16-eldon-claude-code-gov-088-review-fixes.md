# Session log: gov-088-review-fixes

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-088

## Summary
Fixes the independent review of PR #757 (Sonnet, REQUEST_CHANGES at ade38fbd), tests first: the approver is now one exact ADR header line instead of a word match, the record lines count only in a header paragraph of their own, `--exclusion-hash` fails on an unreadable criteria file, and GATES.md describes the record, the hash line, the drop-all behaviour and the check's limits. The check still fails closed; the row stays `doing`.

## Files touched
- scripts/phase_exit_check.py: `_adr_header_line` (one raw and one live occurrence, column 0, before any heading after the title, in a paragraph that holds only record lines) used for the hash line and the new `Excluded markets approved by: eldon, partner` line (Medium 1, Low 4 and 7, coordinator items 7 and 9); `_approved_by` word match removed; `_adr_accepted` reads `Approved by:` from live text (0 changes over every real ADR, 605 checks); `--exclusion-hash` reads the criteria strictly and exits 1 with no hash (Low 9, item 11).
- scripts/tests/test_phase_exit_check.py: negated, pending, fenced, commented, duplicated, quoted, body-only, ADR-0104-paragraph, mixed-paragraph and after-heading approver cases; `--exclusion-hash` failure cases; a `main()` run that drops every exclusion without the approver line.
- docs/GATES.md: two bullets under Market release describing the record check and its limits (finding 2, 3, 5, 8). No criteria changed.
- docs/specs/excluded-markets-record.json: `_note` only.

## Decisions
- Not fixed in code, documented in GATES.md: the record binds consistency, not acceptance (High residual, finding 2), and `--tag-guard` trusts an ADR added in the same PR (finding 8). A merge-base guard would stop the founders' one-PR flow (new ADR, criteria, record together), which changes the approval rule; requiring review on `main` is a repo setting. Both are founder decisions.
- Working-tree reads (Low 5): documented; run an exit on a clean checkout of the commit being recorded.
- Security review of this diff (Sonnet): Medium (other words in the record paragraph) and Low (later headings) fixed here. Remaining Low: an `Approved by:` line in a link title still satisfies `_adr_accepted`'s non-empty check; the structured line is now the real approver check.

## Founder steps (replaces step 4 of the 2026-12-16 exclusion-record log)
In one PR: 1. pick a new ADR number; 2. re-point `excluded_markets` to it (RULES 48 criteria change); 3. run `python3 scripts/phase_exit_check.py --exclusion-hash`; 4. in the ADR header, after the `Excluded markets: SA, AE` line and a blank line, add a paragraph of exactly two lines, `Excluded markets approved by: eldon, partner` and `Excluded markets hash: sha256:<hex>`, with a blank line after it; 5. both founders accept the ADR; 6. fill the record (approver `eldon, partner`, the same hash).

## Tokens or cost
Unknown.

## Next step
GOV-088: founders do the steps above, and decide on review-required for `main` or a merge-base guard.
