# Session log: plt-041-adr-and-readme

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: PLT-041

## Summary
Addressed the partner's standing findings on PR 494. Medium 2 was resolved by the partner's comment ("i agree", 2026-12-04). Medium 1: added ADR-0088 recording the model-call 0.4.0 redact change (new ADR, not an edit of ADR-0054, because PLT-042 edits that file in PR 493). Low 3: contracts/README.md now lists 0.4.0. Low 4 (money fields scanned on the integer part) is a design decision left open for Eldon; Low 5 is a note, no change.

## Files touched
- docs/decisions/ADR-0088-model-call-0-4-0-redact-transform.md, docs/decisions/INDEX.md: new ADR and row
- contracts/README.md: model-call row 0.4.0
- contracts/model-call.md: decision link to ADR-0088 (wording only)

## Decisions
- [ADR-0088](../decisions/ADR-0088-model-call-0-4-0-redact-transform.md) (Proposed).

## Tokens or cost
Unknown or approximate, if known.

## Next step
Eldon decides Low 4 (large totals) for PLT-041; partner adds the gateway redact-check row; update ADR-0054 wording once PR 493 lands.
