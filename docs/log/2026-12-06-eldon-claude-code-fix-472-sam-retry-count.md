# Session log: fix-472-sam-retry-count

Date: 2026-12-06
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: OPR-022

## Summary
Fixed Sam's fix-check findings on #472 at 7ad13732: a failed `delete_expired` recorded every due row as purged even when nothing was removed, so a retry was counted twice against the cap and could halt a tenant with no way to lift it; and OPR-024 still said "operator overrides".

## Files touched
- services/operate/memory/service.py: after a failed delete the due rows are re-read and only rows really gone are counted (all of them if the re-read fails); the override grant is kept only when nothing was removed. Same code path for the normal and the override run.
- services/operate/memory/tests/test_memory.py: two tests for a non-committing delete failure (normal path retry no longer halts; override path counts nothing).
- docs/PLAN.md: OPR-024 wording.

## Decisions
- None new; follows the finding's stated fix.

## Verification
- `pytest services/operate/memory/tests`: 163 passed.

## Tokens or cost
Unknown.

## Next step
Different-model security review (Tier 3), Eldon's line-by-line, ADR-0091 acceptance.
