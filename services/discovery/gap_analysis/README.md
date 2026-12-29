# gap_analysis (DSC-006)

Deterministic comparison of a Blueprint draft with the component library. No model calls, clock or randomness. Feeds the component request pipeline (BPL-016) and the quote generator (DSC-008).

```
from gap_analysis import analyse
report = analyse(blueprint_dict, library)   # library: registry.Registry or a list of raw manifest dicts
```
`tax_library` (optional) is what counts for the tax needs, when `library` also holds samples: the statutory kinds and the VAT report (`TAX_REPORTS`). A sample never covers one (ADR-0174). Without it `library` counts for them too.
`environment` (default `"sandbox"`; `"production"` needs certified or regulated) decides which components are eligible.

## Requirements read from the Blueprint
| Kind | Source | Covered when |
|---|---|---|
| `compliance` | `compliance.eInvoicing` (mode other than none) | the named `componentId` is in the library and provides a `compliance.` capability |
| `component` | `components[]` bindings, and the `needs` argument: parts this kind of business needs and the Blueprint does not hold (WEB-062, `sector_needs.json`) | the component exists in a version inside `versionRange` |
| `entity`, `workflow`, `report` | same-named arrays | a manifest provides an artifact of the same type and ref |
| `integration`, `vat`, `payroll`, `wps`, `platform` | `integrations[].connector` gives `integration.<connector>`; registered VAT gives `vat.<cc>`; payroll gives `payroll.<cc>` and `wps.<cc>`; roles and approvals give `platform.roles` and `platform.approvals` | an eligible manifest provides that capability id (Q-340) |

An area that cannot be mapped (no connector id, no country) is `not_analysed`: it counts as uncovered, sets `summary.blocks_production` and is never skipped. An uncovered named `component` binding also becomes a component request (Q-403, Q-423).

The kinds of the report (`KINDS`) and the statutory ones (`RIGID_KINDS`: compliance, vat, payroll, wps; `kind_hint` rigid) are defined once, in the contract `contracts/gap-analysis-kinds.json` (ADR-0101); its `kinds` order is the report order DSC-020 shipped (integration before vat). Gap analysis, quote and owner approval read it through `services/discovery/gap_kinds.py`, the component request pipeline through its own reader; both refuse a malformed file at import (BPL-075, enforced by `tests/test_kinds_one_source.py`). Changing it changes the contract: ADR and security review.

## Status
- `covered`: an admitted, eligible manifest provides it, in a version every binding accepts, its own `requires` are met, the binding's parameters fit the manifest and the engine target is tested.
- `partial` (configuration gap): matched, but a parameter is unknown, invalid or missing, or the manifest is not tested against the engine target.
- `not_analysed`: the area has no capability id yet (see above), or `needs` holds `{"ref": "business.needs", "listed": false}`: a kind of business without a list of its needs, which a person has to look at (reason `needs_not_listed`, no component request). Also `vat.number`: the company is registered for VAT and its number is not in the Blueprint (reason `vat_number_missing`, no component request).
- `uncovered`: anything else, including a draft-level manifest, an unsatisfiable or invalid range, unmet `requires`, and a rejected or malformed library entry. Uncovered requirements become `component_requests` (stable `request_key`, evidence ids, `kind_hint` rigid for a rigid kind). `blocks_production` is reported here; enforcement lands with BPL-071.

Several providers: the one the item names as `implements`, then a bound component, then the lowest component id; highest version per component. Others are listed in `alternatives` with reason `duplicate_providers`.

## Output
`requirements[]` sorted by kind (compliance, component, entity, workflow, report) then ref; each has `status`, `reasons[]` (`code`, i18n `key`, `params`, `labels` ar and en), `evidence[]` (`blueprint` JSON pointer, `provenance`, `manifest` id@version), `match`, `alternatives`. `summary` has counts, `malformed_blueprint_items` and `library_entries_rejected`. Labels live in `labels.json` (ar and en, same keys and placeholders, enforced by a test).

Run: `uv run --no-project --with pytest --with jsonschema --with "pydantic>=2" --with hijridate==2.6.0 python -W ignore -m pytest services/discovery/gap_analysis -q -p no:cacheprovider`
