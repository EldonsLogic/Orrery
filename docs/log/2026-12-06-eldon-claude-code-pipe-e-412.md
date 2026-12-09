# Session log: pipe-e-412

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5, independent review by fable
Plan IDs: BPL-066

## Summary
Line-by-line delta review of #412 since 1ff344d7; #409's new head merged in (conflicts in the DSC-025 files taken from #409, PLAN and open-questions keep #412's rows). A product block field is now refused when it is computed or any role hides it (a campaign mails it to every recipient); tests for each display type, an unknown type and the prose. The sam-findings log of this branch still holds template text (a committed log is not edited): its content is: Summary - Sam's #412 findings fixed (display-type rule, BPL-060 ownership); Files - rules_modules.py, test_modules.py, blueprint-modules.md, PLAN; Tokens - not measured; Next - partner review of #412.

## Files touched
- services/blueprint/validator/rules_modules.py: hidden and computed check, new parameter.
- services/blueprint/tests/test_modules.py, contracts/blueprint.schema.json, contracts/blueprint-modules.md, services/blueprint/README.md: tests and prose.

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
Partner re-review of #412; merge #409 first. BPL-060 owns item-concept and contrast checks.
