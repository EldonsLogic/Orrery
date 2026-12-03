# Session log: dsc-020-discovery-followups

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / Sonnet 5.5
Plan IDs: DSC-020

## Summary
Implemented the DSC-020 follow-ups from the GOV-075 answers, tests first: full UTS #39 confusables table with NFKC-first comparison copy (Q-93), hidden-style detection and the `hidden_row_ranges` stat (Q-111, Q-137), Odoo version allow-list and edition record (Q-113), held-back needs-owner rows and unsupported-case flags in pre-validation (Q-130, Q-132), gap-analysis capability areas, `not_analysed` and component requests for uncovered bindings (Q-340, Q-403, Q-423). Left for a human: the bare rial sign meaning (Q-117). Row stays `doing` because of that item.

## Delegated tasks
- None; done in this session.

## Files touched
- `services/discovery/connectors/confusables.py`, `connectors/confusables/` (vendored data, licence, PROVENANCE.md), `sanitise.py`, `runner.py`: Q-93.
- `services/discovery/connectors/tabular/xlsx.py`, `connector.py`: Q-111, Q-137.
- `services/discovery/connectors/odoo/*`: Q-113.
- `services/discovery/prevalidate/*`: Q-130, Q-132 (new codes PRE-702, PRE-901, PRE-902, PRE-903; config keys `base_currency`, `vat_rate`, `return_types`, `transfer_types`; report field `held`).
- `services/discovery/gap_analysis/*`: Q-340, Q-403, Q-423.
- Tests under `services/discovery/tests/` and `gap_analysis/tests/`; `docs/PLAN.md` (DSC-020 doing).

## Decisions
- No new ADR; each change follows the answered open question named above.
- Not done, by design: Q-117 (bare rial sign; the stack scan left it for a human), and the audit sink being mandatory once persistence exists (Q-137: no persistence yet). ZWJ and ZWNJ are already stripped only from the model-facing copy.

## Tokens or cost
Unknown.

## Next step
Human decision on Q-117 (DSC-014 document intake, no code present on this stack); then flip DSC-020 to done. Retarget the PR to main after #371 merges.

Cross-lane: approved by partner (PR #464 comment, 2026-12-03)
