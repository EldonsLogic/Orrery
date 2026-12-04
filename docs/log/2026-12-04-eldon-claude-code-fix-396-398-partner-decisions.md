# Session log: fix-396-398-partner-decisions

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-053,BPL-054,BPL-055

## Summary
Records the partner's decisions of 2026-12-04 on PRs #396, #397 and #398 and fixes the findings that stayed open, in chain order. Eldon's line-by-line on these Tier 3 PRs is still owed; nothing here is his review.

## Partner decisions (sayegh9, 2026-12-04, as posted on each PR)
- #396 (BPL-053): "Accept". The scope lines this PR adds to the partner's BPL-057 row are accepted.
- #397 (BPL-054): "Agree". The two validator guards left to BPL-060 (model-drafted manufacturing module; `hour_rate` on an unbound routing entity) are Low for now, because compile refuses every module block. They must be closed before BPL-058 or BPL-062 unblock.
- #398 (BPL-055): "the same-family review count as the founder review". The Claude Opus 5.5 round-2 review is accepted as the RULES 42 review of the consent rules. A second #398 decision (sayegh9, 2026-12-04, "Accept it."): the text this PR adds to the partner's BPL-059 row ("Not certified before Eldon's BPL-060 to BPL-062") is accepted, which closes review Low 4. #398 still must not merge before #394 has both STOP fixes (Q-703, Q-720).

## Fixes
- #396: adding or replacing the `timesheets` block is `compliance` (bpdiff classify, diff README rule 2); a task status `engineStatus` change is `destructive` (rule 6); tests added.
- #397: WEB-037 row restored to the main wording from GOV-078; the example lists a purchase-order component for subcontracting.
- #398: DSC-023 go-live clause (GOV-089) restored and WEB-037 kept at the main wording; segment filters get their own schema shape (`segmentFilter`: short scalars, flat lists of at most 20); new validator rule BP-MOD-006 allows only is_set and is_not_set on phone and email fields; negative cases and tests added. Not fixed: review Low 3 (adding an integration or a mapping is `config`), because reclassifying it changes compiler golden and snapshot files outside this PR; left as an open follow-up. Review Low 4 (BPL-059 wording) was accepted by the partner.

## Files touched
See each PR's diff; no file outside the three PRs' existing set plus this log.

## Decisions
- None new; the partner decisions above are recorded here.

## Tokens or cost
Moderate.

## Next step
Eldon's line-by-line on #396, #397, #398. #398 waits for #394.
