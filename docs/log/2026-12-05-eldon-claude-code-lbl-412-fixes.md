# Session log: lbl-412-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: BPL-066

## Summary
Fixes from Eldon's line-by-line review of #412 (40 items): the red python-tests check, open tracking fixed off, saved email blocks and the email integration direction validated, whole emailTemplates and abTests arrays classed compliance, and #409's three later review commits carried over (cherry-picked, so main's later commits do not enter this PR).

## Files touched
- services/blueprint/fixtures/registry/marketing.core.json: provides `marketing.email_campaign` (cause of the red CI check).
- contracts/blueprint.schema.json, contracts/blueprint-modules.md, contracts/examples/invalid/blueprint-modules-email-cases.json, contracts/tests/test_blueprint_modules.py: `tracking.opens` is `const false` until DSC-026; cross-channel STOP stated as proposed (Q-725); rule text drops the `opens` winner metric.
- services/blueprint/validator/rules_modules.py, services/blueprint/tests/test_modules.py: BP-MOD-007 refuses an email integration that does not send out; BP-MOD-008 checks saved `emailBlocks` like inline blocks; `opens` dropped from the winner-metric map.
- services/blueprint/diff/bpdiff/classify.py, services/blueprint/tests/diff/test_bpdiff_classify.py: the whole `emailTemplates` array (add, remove, replace) and the first `abTests` array are compliance.
- services/blueprint/README.md, docs/decisions/ADR-0079-engine-core-modules-in-the-blueprint.md, docs/log/2026-12-02-eldon-claude-code-bpl-066-email-marketing-adr-0076-renumber.md: text follows the fixes; template placeholder removed.
- DSC-025 files: cherry-picks of #409's 60af103f, 23315d5a and a63b3774 (open-questions conflict resolved keeping both PRs' rows, Q-755/Q-756 renumbered to Q-764/Q-765 as on #409).

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
BPL-066: merge #409 and then #398 before #412; after #409 lands, merging main into this branch should bring the DSC-025 files with no content change.
