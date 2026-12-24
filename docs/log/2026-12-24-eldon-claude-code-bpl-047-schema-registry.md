# Session log: bpl-047-schema-registry

Date: 2026-12-24
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: BPL-047

## Summary
One slice of BPL-047 (Tier 3): one registry of Blueprint schema versions, `meta.schemaVersion` equal to the schema file's version (Blueprint 0.16.0), and a checked migration chain (Q-88, Q-89, Q-141; ADR-0144 Proposed).

## Files touched
- `contracts/blueprint-versions.json` (new list), `contracts/blueprint-versions/blueprint-0.1.0.schema.json` (byte copy of the 0.15.0 file from main, frozen by sha256), `contracts/blueprint.schema.json` (three lines: `$id`, `version`, the `schemaVersion` value), examples, contract tests, README and changelog.
- `services/blueprint/validator/versions.py` (the registry); the validator picks the schema the document names; new codes `BP-VER-001` to `BP-VER-003`.
- `services/blueprint/migrate/`: `steps.py` (0.1.0 to 0.16.0, label only), every document checked before the first step and after every step.
- `services/blueprint/diff/bpdiff/`: a diff across schema versions is refused (`BPD-INPUT-004`).
- `services/discovery/accountant_view/view.py`, `services/discovery/template_flow/flow.py`, `scripts/check_contracts.py`: read the schema by version.
- `services/studio/static/i18n.js`: English and Arabic text for the three new codes.
- `docs/architecture/blueprint-versioning.md`, `docs/PLAN.md` (row BPL-047 stays `doing`), ADR-0144 and its index row.

## Decisions
- ADR-0144 (Proposed) with two open points for the founders: when production paths accept only the current version, and one step instead of one per contract number.
- The samples, the template and the engine mappings stay 0.1.0 documents, unchanged byte for byte.

## Next step
Review of the PR (Tier 3). Still open in BPL-047: the engine mapping hash and `touchesLedgerOrTax` (Q-55, Q-59), then open point 1 of ADR-0144.
