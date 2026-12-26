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

## Tests
- Blueprint 4560, contracts 1389, discovery 860 and 463, studio 190, operate 3912, control-plane migration 66, evals rehearsal 23, scripts 35: passed. New chain and version tests again after two additions: 196 passed.
- 26 rules broken one at a time, each caught by a named test. Two breaks first went unnoticed (a middle version without a schema, a step that fills in a default); tests added for both.
- Seen and left alone: `services/studio/tests/test_apphost_decide.py::test_a_foreign_origin_is_refused` sometimes fails with a connection reset, on `main` too (1 of 12 repeats there, 2 of 12 on this branch).
- Not run here: a real bench, the full `apps/engine` and `evals` suites. The Arabic texts of the three new codes need a native reader.

## Next step
Review of the PR (Tier 3). Still open in BPL-047: the engine mapping hash and `touchesLedgerOrTax` (Q-55, Q-59), then open point 1 of ADR-0144.
