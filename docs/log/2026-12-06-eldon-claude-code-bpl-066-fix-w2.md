# Session log: bpl-066-fix-w2

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: BPL-066

## Summary
Fixed Sam's round-4 findings on #412: product-block check now also refuses a field restricted by visibleToRoles (inline and saved blocks); main merged in.

## Files touched
- services/blueprint/validator/rules_modules.py: BP-MOD-008 judges visibleToRoles against the roles that can read the entity (fail closed with none)
- contracts/blueprint.schema.json, services/blueprint/README.md: rule prose names both mechanisms
- services/blueprint/tests/test_modules.py: tests first (red, then green)

## Decisions
- None new; open items are listed in the PR comment.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Tier 3 (contracts, consent): a different-model security review follows. BPL-060 still owns item-concept and contrast checks.
