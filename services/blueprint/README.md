# services/blueprint

Status: draft (validator implemented, BPL-003; compiler implemented, BPL-004; token resolver implemented, BRD-004; simulator implemented, BPL-018, see [simulator.md](../../docs/architecture/simulator.md); diff, registry, factory queue not started)
Owner: unassigned

Purpose: Part 2 service layer. Blueprint validator, compiler (neutral form + adapter calls), simulator, registry, factory queue, branding token resolver. The change engine itself lives in [apps/engine](../../apps/engine/README.md). Spec: [02-blueprint-and-library](../../docs/specs/02-blueprint-and-library.md).

## Blueprint validator

Python package `validator/`, for contract 1 ([blueprint.schema.json](../../contracts/blueprint.schema.json) v0.1.0). Dependencies: standard library and `jsonschema` (see `requirements.txt`; `pytest` for tests).

```
validate(blueprint: dict, ctx: ValidationContext | None = None) -> Report
```

- Step 1: JSON Schema draft 2020-12 (`BP-SCHEMA-001`). The contract's custom `version` and `x-validator-rules` keywords are unknown keywords and are ignored. `date` and `date-time` formats are checked.
- Step 2: one function per `x-validator-rules` entry, the module entries (ADR-0079) included: `BP-MOD-001` to `BP-MOD-022`, each named in the contract's module entries (Blueprint 0.15.0). Cross-checks still run when the schema step found errors, and are defensive about shapes. The validator never raises for bad input: it returns errors (fail closed). A rule that cannot run on a malformed shape reports `BP-INTERNAL-001`.
- `Report`: `ok`, `errors`, `warnings` (each an `Issue` with `code`, JSON-pointer `path`, `message`) and `adjustments` (colour proposals).
- `ValidationContext` (all optional): `registry` (component id -> list of manifests), `metrics`, `connectors` (id sets), `assets` (assetId -> record), `entitlements`, `pack_locales`, `schema_path`. Anything that needs a registry that was not supplied gives a "not checked" warning, except rule 12 (fails closed).
- `resolve_locale(blueprint, ctx)` returns `company.locale` with omitted fields filled from `DEFAULT_PACK_LOCALES` (sa, ae, eg, qa; qa is UNVERIFIED). Those values are placeholder defaults; the country pack (CMP-021) is authoritative.

### Run

From this folder: `python3 -m validator path/to/blueprint.json [--registry DIR] [--entitlement white_label]`.
From the repo root: `PYTHONPATH=services/blueprint python3 -m validator FILE`, or `python3 services/blueprint/validator/__main__.py FILE`.
`--registry` is a folder of component manifest JSON files. Output lines look like `ERROR BP-REF-001 /entities/2/workflow: ...`, then `WARN` and `ADJUST` lines. Exit 0 when there are no errors, 1 otherwise (including unreadable input).

Tests: `python3 -m pytest services/blueprint/tests -q` (from the repo root; `tests/conftest.py` sets the import path). Test manifests are fictional and live in `tests/fixture_registry.py` as Python data.

### Rules and codes

| # | x-validator-rule (short) | Codes |
|---|---|---|
| 1 | Locale: omitted fields resolve from the pack; weekend days not in workDays; hours from < to; fixed_dates periods valid and not overlapping | `BP-LOC-001` workDays contains weekend day; `BP-LOC-002` fixed_dates period needs valid from/to, from <= to; `BP-LOC-003` hours.from not before hours.to (also in reduced periods); `BP-LOC-004` reduced periods overlap |
| 2 | Country, pack id and holiday calendar agree | `BP-CTRY-001` compliance.country differs from company.country; `BP-CTRY-002` pack id prefix; `BP-CTRY-003` holiday calendar prefix |
| 3 | Ids unique per collection; every reference resolves | `BP-ID-001` duplicate id (locations, components, entities, fields and relations per entity, workflows, states and transitions per workflow, roles, approvals, reports, integrations, select option values, reduced periods); `BP-REF-001` unresolved reference (incl. approval step roles, which is where rule 6 "steps reference roles" is checked); `BP-REF-002` metrics or connectors not checked (warning, no registry); `BP-REF-003` metric or connector not in the supplied registry |
| 4 | Every localizedText covers every locale in meta.locales | `BP-I18N-001` missing locale (found by walking the contract's `$ref`s to `localizedText`, so every position is covered); `BP-I18N-002` meta or i18n default locale not in meta.locales; `BP-I18N-003` company language not in meta.locales |
| 5 | Workflow graph | `BP-WF-001` not exactly one initial; `BP-WF-002` no final; `BP-WF-003` unreachable state; `BP-WF-004` non-final state without outgoing transition; `BP-WF-005` transition out of a final state (warning) |
| 6 | Approvals | `BP-APR-002` step orders not unique or not contiguous from 1; `BP-APR-003` selfApproval true without owner approve (see below) |
| 7 | Role scope | `BP-ROLE-001` scope value not a location of that kind; `BP-ROLE-002` no admin role; `BP-ROLE-003` no owner-function role (warning) |
| 8 | Component bindings vs registry | `BP-CMP-001` not in registry; `BP-CMP-002` no version satisfies range; `BP-CMP-003` manifest `requires` not met by listed components; `BP-CMP-004` adapter or versionSet not covered; `BP-CMP-005` not checked, no registry (warning); `BP-CMP-006` engineTarget absent (warning); `BP-CMP-007` range syntax invalid. Binding ids not listed in `components` are `BP-REF-001` |
| 9 | computed.function is provided by a bound component | `BP-FN-001` not provided; `BP-FN-002` not checked, no registry (warning) |
| 10 | Branding contrast in both themes | `BP-BRAND-001` reject (error); `BP-BRAND-002` auto-adjust (warning plus `report.adjustments`) |
| 11 | Brand assets match stored records | `BP-ASSET-001` field mismatch or record not sanitised; `BP-ASSET-002` no record; `BP-ASSET-003` not checked, no records (warning) |
| 12 | poweredBy.show=false needs white label | `BP-WL-001` (also when no context: fail closed) |
| 13 | SA e-invoicing needs Arabic documents and VAT number | `BP-EINV-001` documentLanguages lacks `ar`; `BP-EINV-002` company.vatNumber missing; `BP-EINV-003` a `zatca` mode or the component `compliance.zatca_sa` outside Saudi Arabia |
| 14 | Department assistants (ADR-0043) | `BP-AST-001` unknown role; `BP-AST-002` no role works in the department; `BP-AST-003` role not in the department (owner and general manager may invoke any); `BP-AST-005` approve, reject, submit, cancel, amend or delete verb, `approval.decide`, blueprint or protected bank, contact or access tool, a write other than create, update or export on a ledger- or stock-class entity, or an approve, reject or reversal move (or one with its own approval rule) in a transition allowlist, all checked with or without a tool set; `BP-AST-006` tool names no entity or allowlisted platform tool, is not in the supplied tool set, or an allowlisted transition does not exist; `BP-AST-007` above R2 or unknown risk; `BP-AST-008` not agent-creatable; `BP-AST-009` R2 without `confirm`; `BP-AST-010` no assistant role may call it; `BP-AST-011` limit above platform or plan cap, or inconsistent; `BP-AST-012` instructions key not in overrides or catalog; `BP-AST-014` and `BP-AST-015` not checked, no tool set or catalog (warnings: static refusals still run); `BP-AST-016` memory tool while `memory.scope` is `none`; `BP-ID-001` duplicate assistant id or tool entry. `BP-AST-004` and `BP-AST-013` are reserved. With `owner` listed, `BP-AST-010` is weak; the runtime still intersects with the user's own role |
| 15 | Modules (ADR-0079) | `BP-MOD-001` a field id, relation id or component parameter on a module-bound entity, on an entity that lists the module component with mode `implements` (bound or not), or on their `child_table` rows at any depth, is an engine rigid-zone field of that concept's engine record ([contracts/engine-rigid-fields.json](../../contracts/engine-rigid-fields.json): valuation, costing, posting, tax and ledger fields); fails closed when the list is missing, malformed (a record's `fields` or row group is not a dict of lists) or a concept is not in it; the list is read from beside `ctx.schema_path` when given. Custom fields with any other name, money-typed included, pass; `BP-MOD-002` a timeline or calendar field is not a date or datetime field of the view's concept entity; `BP-MOD-003` `timesheets.invoicingComponent` not listed, or, when the registry is known, absent from it, not rigid, or providing no invoicing capability (`core.sales_invoice.*`); with no registry it gives the warning "invoicing component not checked: no registry"; `BP-MOD-004` a manufacturing warehouse is not a location of kind warehouse, or WIP, finished goods and scrap are not three different warehouses; `BP-MOD-005` messaging is enabled with no integration, or `channels.messaging.integration` does not resolve, its connector is not in `x-messaging-connectors` (DSC-022 ids; `msg.meta_instagram` held back: replies only, ADR-0149) or its `direction` is not `out` or `both`; `BP-MOD-006` a segment filter with a value on a phone or email field of the audience entity (or one hop away through a relation or a link field), or with a phone- or email-shaped literal on any field (Unicode digits read as digits and every other character, such as spaces, dashes, minus, `~`, `:`, `ext` or a `tel:` prefix, ignored as a separator, so a string holding 8 or more digits is refused; a whole number of 8 digits or more on a non-numeric field or 9 or more on a numeric one; a date-shaped literal unless it is a real date in 1900 to 2100 on a date or datetime field); unresolved audience, relation or field fails closed (a presence test carries no value but its field must resolve, a dotted path must hop through a declared relation or link field to an entity that exists). Field visibility, any op including presence (Blueprint 0.12.0 and 0.14.0): a filter is refused on a computed field, a field in `hiddenFields` of a role in the segment's `visibleToRoles`, or a field whose own `visibleToRoles` lacks a role of the segment (the leaf, and the link field of a link hop), and when a segment role has no permission row on the audience entity, the hop target, the target of a link field that shares the relation's id, or the target of a bare relation id (only a `child_table` relation to a `child` entity follows the parent's row). `BP-MOD-007` `channels.email.integration` does not resolve, its connector is not in `x-email-connectors` (DSC-025 ids), or its direction is not `out` or `both`; `BP-MOD-008` an email template has two variants for one locale or misses a `meta.locales` locale, a saved block reference does not resolve to a block of the same locale, a variant locale is not in `meta.locales`, or a product block (inline or saved in `emailBlocks`) entity or field does not resolve, its entity is not a catalogue entity (not bound to the `item` concept) or its field is not a plain display type (string, text, integer, decimal, money, percent, boolean, date, datetime, select: so a phone, email, link, attachment or unknown type is refused), is computed, or is hidden from any role (`hiddenFields`, or a `visibleToRoles` list that leaves out a role that can read the entity); `BP-MOD-009` A/B variant shares do not sum to 100, a template reference does not resolve, or the winner metric is `opens` or `clicks` without that tracking on; `BP-MOD-010` an email send window does not run forward, or a country has two windows. Cross-rules (BPL-060, `rules_module_cross.py`; checks that need component capabilities warn "not checked" without a registry): `BP-MOD-011` module component not listed or not providing `<module>.module`; `012` a concept entity does not exist, two concepts of a module share one, or it has not exactly one implementer (the module component, or the owner of a shared concept); `013` a module role does not exist or lacks read on a required concept entity; `014` a module metric without its module or outside its vocabulary; `015` duplicate stage, lead source or lost reason id, or open-stage probabilities not increasing; `016` duplicate status or view id, a board status that does not resolve or is not in exactly one column, or a view role that does not exist or cannot read; `017` an extra entity implements the manufacturing component, or subcontracting lacks a purchase order component or a role with submit, or an assistant or a role-less workflow move acts on the receipt; `018` a manufacturing module that is not template or manual and not human-edited (Q-421); `019` marketing without CRM, a different campaign entity, a duplicate segment id or unknown segment role; `020` an assistant tool other than get, list or export on campaign records; `021` the catalogue (`item`) entity is bound as something else or does not implement the item concept; `022` unsubscribe and footer text below 4.5:1 (`fixed_block_contrast_failures`, which the renderer must also call). `BP-MOD-006` now needs a presence filter's field to resolve too |
| - | Schema, internal | `BP-SCHEMA-001` schema violation or input not an object; `BP-INTERNAL-001` a rule could not run on malformed input |

### Interpretations and limits

- Rule 1: the contract has a single hours range, so "periods must not overlap" is checked as from < to, plus overlap between `fixed_dates` reduced periods. Checks run on the resolved locale, so an explicit weekend that collides with defaulted work days is caught. `ramadan` periods carry no dates and are not overlap-checked.
- The message of a schema violation repeats the refused value, except for `company.vatNumber` and `company.crNumber`: these name the rule only (ADR-0170).
- Rule 6: "a role cannot approve its own submission unless selfApproval is true and the owner role holds it" is read literally: `selfApproval: true` is accepted only if some role with `function: owner` has the `approve` action on `appliesTo.entity`. `false` is always accepted.
- Rule 8: `engineRange` is a range over the engine's own versions, which the Blueprint does not state, so it is not evaluated. The check compares the adapter, and `meta.engineTarget.versionSet` against the manifest's `testedAgainst`. The registry version used is the highest one inside the Blueprint's `versionRange`. A `requires` entry with `component` needs that component listed and its resolved version inside the range; one with `capability` needs another listed component providing it, in range. The range matcher (`semver.py`) supports exact, `^`, `~`, `>=`, `<=`, `>`, `<`, x-ranges, space (AND) and `||` (OR); hyphen ranges are not supported and report `BP-CMP-007`.
- Rule 9: the manifest schema expresses provided functions as a `provides[].artifacts[]` entry with `type: function` and `ref` equal to the function id. A function is accepted if a component bound to the same entity (in its resolved version) provides it. No prefix heuristic is used.
- Rule 10: surfaces come from `validator/theme_surfaces.py` (copied from `docs/brand/tokens/tokens.json`; a test fails if they drift; docs are never read at runtime). Each colour is tested per theme against both the surface and the background token. Thresholds: `primaryColour` 4.5:1 (it is used for text and links); `accentColour` 3:1 (graphics only, per the token notes). No colour can reach 4.5:1 on both a near-white and a near-black surface, so the light and dark themes are judged separately and each failing theme gets its own proposal. Rule 10 calls the token resolver's OKLCH derive (`tokens.brand_tools.derive_colours`, themeAlgo 1), so the validator and the resolver give the same verdict. A derive refusal is `BP-BRAND-001`. In the light theme, a colour the derive has to darken to reach AA is `BP-BRAND-002` with the derive's proposal in `report.adjustments`. The warning and the adjustment name the pair that actually failed (`pair`, e.g. `secondary-pressed/background`) with its `ratioBefore` and `ratioAfter` and that pair's minimum as `threshold`, taken from the derive's own pair list (`tokens.brand_tools.failing_pair`); `ratioBefore < threshold <= ratioAfter` always holds. Hex values are matched with `fullmatch` like the resolver; a present but malformed `accentColour` is `BP-BRAND-001`. Rule 10 reports light-theme adjustments only: dark-theme derivations are silent, because the derive is authoritative there. Not covered here: text-on-primary label colour, focus ring and distance from status hues (theming.md lists them; the thresholds there are not final).
- Rule 11: each `assetRef` (logo on light/dark, favicon asset, login background) must equal the record for its `assetId` on mediaType, bytes, sha256, widthPx, heightPx and sanitised (same value and type); the record itself must be sanitised.
- Rule 13: uses `compliance.country`.
- Metrics and connectors are only checked against registries passed in the context.

## Component registry

Python package `registry/` (BPL-010). Standard library, `jsonschema`, and `validator.semver` (imported, not copied). Storage sits behind `ManifestStore` (`read_all()`), so a service can replace the first backend, `DirectoryStore`: a folder of manifest JSON files, `<dir>/<component id>.json`, one manifest per file, version inside the manifest. Extra versions of one component in the same folder use `<component id>@<version>.json`. The file name must match the manifest.

```python
from registry import Registry
reg = Registry.load("path/to/manifests")           # reg.issues, reg.errors, reg.warnings, reg.ok
reg.list_components(); reg.versions(cid); reg.get(cid, version)
reg.resolve(cid, "^0.1.0")                         # highest satisfying version, None if none; bad range raises ValueError
reg.provides("sales.invoice.issue")                # capability or function name -> [(id, version)]
reg.as_validation_context_registry()               # ValidationContext(registry=...) shape
reg.compatible(blueprint["components"], blueprint["meta"]["engineTarget"])   # per-component ok and reasons
```

### Run

From this folder: `python3 -m registry list|show|check DIR [--strict]` (`show` also takes `COMPONENT [--version V | --range R]`). From the repo root: `PYTHONPATH=services/blueprint python3 -m registry check DIR`. Exit 0 when the registry has no errors, 1 otherwise (including an unreadable folder). Tests are under `tests/registry/` and run with the rest of the suite.

### Report library (BPL-073)

`library/reports/` holds one manifest per report of the trading and distribution template (`reports.<report id>`, six in all). Each declares one `report` artifact (the definition comes from the Blueprint), requires the entity capability it reads, and computes no figure. A report that reads an entity owned by a rigid component is flagged `touchesLedgerOrTax` (Q-59, fail closed): receivables aging, payables aging, stock on hand and the VAT summary; the rule for read-only reports is Q-849. The trading and distribution template binds all six in `components`. They ship at level `tested`; certification needs a named review. `reports.vat_summary` stays at `tested` until it requires the capability of the calculation authority for output VAT, input VAT and net payable (Q-848; pinned by the test). `engineCompatibility.testedAgainst: ["set-example"]` is a placeholder: nothing here has run against an engine, so replace it with a real version set before certification. Final home: `components/` ([component-library.md](../../docs/architecture/component-library.md)), the partner's lane, so the partner moves them under a plan row of their own (none yet, Q-850). Checked by `tests/registry/test_report_library.py`, and used by the QA-009 rehearsal in place of a synthetic report stub.

### Admission rules and codes

Fail closed: a manifest with any error is not admitted. Admission checks each manifest alone, then compares the survivors; it does not cascade (a manifest rejected later is still counted as present when others are checked).

| Code | Severity | Meaning |
|---|---|---|
| `REG-001` | error | Manifest invalid against `component.manifest.schema.json` |
| `REG-002` | error | Licence not recorded (`licence.spdx` empty or `NOASSERTION`; same for third-party entries) |
| `REG-003` | error | Same (id, version) with different content; none of the copies is admitted. Identical copies collapse silently |
| `REG-004` | warning, error with `--strict` | `requires` names a component or capability that no manifest in the registry provides |
| `REG-005` | error | `requires` names a known component or capability but no version satisfies the range, or the range is invalid |
| `REG-006` | error | Blocking tests not evidenced: `certified` or `regulated` with blocking tests needs `ci_run` evidence; `regulated` with a blocking `compliance_sandbox` test needs `compliance_sandbox` evidence |
| `REG-007` | error | File rejected: bad name, symlink, not a regular file, over 1 MB, not JSON or not an object, name differs from manifest id or version, folder unreadable |
| `REG-009` | error | Third-party AGPL (needs an ADR), or other copyleft without `copyleftReviewed: true` |
| `REG-010` | warning | `draft` level: admitted, not usable by tenants |
| `REG-011` | error | `owner.github` is listed in `certification.reviewedBy` (case-insensitive, any level): an owner never reviews their own component (ADR-0034, ADR-0106) |

Limits: the manifest schema has no per-test pass/fail field, so REG-006 checks only what the schema can express (level against evidence kinds). Levels below `certified` are taken at face value. Compatibility mirrors validator rule 8: adapter must equal, `versionSet` must be in `testedAgainst`; `engineRange` is not evaluated. Safety: manifests are parsed as JSON and never executed or imported; component ids and file names are matched against strict patterns before use; lookups never touch the filesystem; results are sorted.

## Blueprint diff

Python package `diff/bpdiff/` (BPL-006). Standard library and `jsonschema` (tests and the optional validator call). Full documentation: [diff/README.md](diff/README.md).

```python
from bpdiff import diff, apply, invert, diff_validated
d = diff(rev_a, rev_b)          # operations, code-computed impact, risk summary, explanation material
apply(d, rev_a) == rev_b        # pure; refuses a foreign base with BPD-BASE-001
apply(invert(d), rev_b) == rev_a   # the stored inverse is the undo point
```

Run from the repo root: `PYTHONPATH=services/blueprint/diff python3 -m bpdiff A.json B.json [--json] [--apply-check]` (exit 0 same, 1 differs, 2 error). `blueprint.propose_change` and `blueprint.explain_diff` build on this; the diff holds no prose. Tests: `tests/diff/`, run with the rest of the suite.

## Compiler

Python package `compiler/` (BPL-004). Reuses `validator`, `registry` and `bpdiff`; standard library and `jsonschema`. Compiles one Blueprint revision into the initial-build artifact (base null) of [compiled-artifact.schema.json](../../contracts/compiled-artifact.schema.json), following [engine-adapter.md](../../contracts/engine-adapter.md) section 9. Deterministic and pure; values in steps are copied verbatim from the Blueprint, never computed. The engine mapping is a gate only (checked against the Blueprint, unknown keys refused), not copied into the artifact.

```python
from compiler import compile_blueprint, plan_view
r = compile_blueprint(blueprint, registry, mapping, environment="sandbox")   # or "production"
r.ok, r.artifact, r.errors        # errors: Issue(code, path, message), sorted; no artifact on refusal
plan_view(r.artifact)             # steps with dependsOn / forwardRefs / unresolved
```

Gates, each fail closed: validator errors (their `BP-*` codes), `CMP-ENV-001` environment, `CMP-REG-*` registry, `CMP-COMP-001..007` (missing, no version in range, not eligible, ledger or tax below the allowed level, engine incompatible, unresolved dependency, cycle), `CMP-MAP-001..008` (schema and unknown keys, unknown Blueprint ids, adapter or version set, contract version, draft mapping in production, grant beyond role, ledger effect without ledger component, precision mismatch), `CMP-ART-001..008` (op without rule, secret-like key, limits, schema or integrity, engine name, duplicate step key, a Link cycle among new entities, or one an incremental Link closes between existing entities (BPL-079, so a rebuild with no base agrees), for an adapter that does not state `features.splitLinkCycles`; with the feature (`compile_blueprint(..., adapter_features=...)`) the cycle is split into a later `field.add`, ADR-0075; 008 a production compile for an adapter whose `artifact_schemas` lacks 0.3.0: production artifacts are always bound to certification levels, ADR-0106), `CMP-INTERNAL-001`. Open questions are listed in `compiler/__init__.py`.

Run from the repo root: `PYTHONPATH=services/blueprint python3 -m compiler BLUEPRINT.json --mapping MAPPING.json --registry DIR [--environment sandbox|production] --out ARTIFACT.json [--plan PLAN.json]` (also `python3 -m services.blueprint.compiler ...`). The default environment is production. Exit 0 artifact written, 1 refused or unreadable. Tests: `tests/compiler/` (golden file `tests/compiler/fixtures/trading-distribution.expected-artifact.json`); the round trip through the fake adapter runs when `services/blueprint/adapter` (BPL-025) is present.

## Event stream

Python package `events/evstream/` (BPL-011), the reference implementation of contract 4: ULIDs, `build_event` (tenant and actor only from the authenticated context), `validate_event` (envelope, per-type data schemas, size, depth and whole-record caps, personal-data minimisation), an append-only `MemoryStore` (per-tenant sequence assigned by the store, dedupe, gap detection, causation check), `redact_for_model`, tenant JSONL export and `verify_chain`. Error codes `EVS-xxx`. Full documentation: [events/README.md](events/README.md).

Run from `services/blueprint/events`: `PYTHONPATH=. python3 -m evstream validate FILE.json|FILE.jsonl` or `types` (exit 0 ok, 1 problems). Tests: `tests/events/`, run with the rest of the suite.

## Blueprint migration

Python package `migrate/` (BPL-021). Pure, deterministic, standard library; reuses `validator` to re-check the result when the target is the schema's current version. `migrate(blueprint, target_version=None, allow_non_draft=None, grant_verifier=None)` finds the chain of registered steps (`@register("0.1.0", "0.2.0")`) from `meta.schemaVersion` to the target (default latest), applies them to a deep copy and returns `MigrationResult(blueprint, steps, errors)`; each step records its change list. Refuses with `MIG-*` codes: malformed, unknown or future versions, downgrades, gaps, a non-draft Blueprint without an `OperatorGrant` (only the control plane builds one: operator, passed step-up, audit reference, and the Blueprint id, revision and target version it is bound to; a grant for another one is `MIG-STATE-002`, as is a malformed or hand-built grant; a frozen state outside the known pre-live states is `MIG-STATE-005`; the control plane also supplies a `grant_verifier` that must return `True`, else `MIG-STATE-003`; the verifier is a caller-supplied hook, not a security boundary until the control plane's real verifier lands (open work in the BPL-047 row), and it runs last so a failed migration does not use up the grant; a `live` Blueprint is refused with `MIG-STATE-004`; the migrated revision is reset to `draft` and `requires_reapproval` is set; Q-87, BPL-047), a step that changes `meta.revision`, `id` or `buildState`, a result the validator rejects. Only 0.1.0 exists, so today a migration is a no-op; tests use a fake 0.1.0 to 0.2.0 step. Rules: [docs/architecture/blueprint-versioning.md](../../docs/architecture/blueprint-versioning.md).

Run from the repo root: `PYTHONPATH=services/blueprint python3 -m migrate BLUEPRINT.json [--to X.Y.Z]` (prints JSON; exit 1 on a refusal). A frozen revision is migrated only by the control plane; the command line cannot do it. Tests: `tests/migrate/`.

## Component factory sandbox

Python package `factory/` (BPL-015). Standard library; reuses `registry` admission. `python3 -m factory check DIR [--run-tests --trusted-source] [--timeout S] [--out REPORT.json]` (from `services/blueprint`). It copies a candidate component (`manifest.json`, artifacts, tests) into a fresh temp folder, validates the manifest against the schema through the registry admission rules, and writes a JSON report (level reached, findings with `FAC-xxx` or `REG-xxx` codes) outside the component. The report path inside the component is refused.

Levels: `none` (refused), `draft` (static checks pass), `tested` (every declared test ran and passed). It never grants `reviewed` or higher: that needs a named reviewer (ADR-0034); a higher declared level only gives warning `FAC-011`.

Limits: 500 files, 1 MB per file, 5 MB total, 120 s wall clock for all tests (process group killed), no symlinks or special files, no absolute or `..` test paths. Test commands come only from a fixed allow-list (`pytest` on a declared test path), with no shell and a scrubbed environment (fixed PATH, HOME and TMPDIR in the temp folder, no inherited variables, so no secrets or proxy settings).

**This is a logical sandbox, not a security boundary.** It uses a temp folder, a scrubbed environment and limits only. Test code still runs as the calling user with network and filesystem access. An OS-level sandbox (plan row INF-014) must exist before running third-party or customer-influenced code. So candidate commands are refused (`FAC-012`) unless `--trusted-source` is passed; the default is manifest and static checks only.

Codes: `FAC-001` candidate folder, `002` manifest, `003` symlink or special file, `004` path traversal, `005` too many files, `006` too big, `007` declared test missing, `008` timeout, `009` blocking test failed, `010` non-blocking test failed (warning), `011` level capped (warning), `012` untrusted source, `013` report path, `014` command not allowed or internal error. Tests: `tests/factory/`.

**AI drafting (BPL-017, [ADR-0065](../../docs/decisions/ADR-0065-ai-drafted-components-enter-factory-as-drafts.md) Proposed).** `factory.drafting.Drafter(port, principal, sandbox_root, owner, audit, source).draft(record_id, now, attempt=1)` refuses any principal that is not human platform staff (`FDR-015`, Q-600). It reads the record from the BPL-016 store `source` and drafts only from a sealed record two people approved, one of them a founder; the request is built from that record and the caller passes no content. It runs the content checks, makes one model call through the model-call port (contracts/model-call.md), requires `provides` to be exactly the approved need, refuses a malformed, rigid or inadmissible draft, writes it to a temp folder under a sandbox root outside the repo, runs the static sandbox check (candidate code is never run: no OS sandbox before INF-014), writes a `pending` audit record, reads and checks the record again, renames the draft into place and writes the final `drafted` record. Any crash is `FDR-010` with an audit record. Codes `FDR-001..020`: see [factory/README.md](factory/README.md). `draft_tests(record_id, now, attempt=1)` takes the same path for the tests and translations of the approved draft ([factory/codegen](factory/codegen/README.md)). The draft stays `draft`, unreviewed, never promoted here. Tests: `tests/factory/test_drafting.py` and `test_drafting_approved_record.py` (fake model port, real BPL-016 pipeline).

**Promotion (BPL-017, ADR-0065 Proposed).** `factory.promotion.Promoter(principal, sandbox_root, candidates_root, drafted, audit, source).promote(review, now)` turns one draft into a candidate. The reviewer is the verified principal: human platform staff with MFA, holding `component_reviewer` (`factory.review`, Q-470), not the requester (taken from the trusted `drafted` audit record, compared after NFKC and casefold) and neither of the two people who approved the request (Q-420). The review names the draft and the manifest and file hashes the reviewer saw. The draft is copied once with `scan.copy_component`, hashed in the copy and moved into a candidates root outside the repo and the sandbox; any change after review is refused. The candidate stays `certification.level: draft`. Every outcome gets an audit record (`pending`, then `candidate` or `refused`); a consumer trusts a candidate only when the latest record for the draft is `candidate`. A draft is promoted at most once per candidates root. Codes: `PRM-001` no verified reviewer or missing role, `002` reviewer is the requester, `003` draft changed or unreadable, `004` no drafted record or draft missing, `005` already promoted, `006` sandbox or candidates root refused, `007` malformed review or time, `008` internal error, `009` the approval no longer stands or is not the one the draft names. Tests: `tests/factory/test_promotion.py`.
## Exceptions register tooling

Python package `exceptions/` (BPL-023), standard library only. Process and columns: [exceptions-register runbook](../../docs/runbooks/exceptions-register.md). The register is one append-only JSON Lines file per tenant in the private tenant record; the caller always passes its path, and the tool refuses a path inside this repo or a symlink. It never creates a default location.

```python
from exceptions import append, summary, reconcile
append(path, {"date": "2026-11-18", "tenant": "t1", "blueprint_rev": 3, "element_pointer": "/roles/clerk",
              "edited_by_hand": "...", "reason": "...", "class": "missing_component",
              "proposed_automation": "...", "owner": "eldon"})   # optional: follow_up, corrects (prior row id)
summary(path)                                  # counts of effective rows by class, tenant, tenant x class
reconcile(path, removals, tenant, revision)    # removals: list of element pointers
```

- Ids are sequential per file (1, 2, ...), assigned on append. Nothing rewrites or deletes a line; a correction is a new row with `corrects` set to an earlier row id of the same tenant, and `summary` counts only rows not corrected.
- A row is refused (nothing written) when text looks like an email, phone number, 9+ digit run, URL with credentials, secret assignment or key-like string, when free text is empty or over its limit (300 or 500 characters), or when a column is missing, unknown or malformed. Text is cleaned (NFKC, control, zero-width and bidi characters removed) and stored as inert data. Refusals carry `EXC-` codes (`errors.py`).
- `reconcile` is the go-live check of the runbook: the rows of tenant plus revision must match the human edits. The CLI takes the JSON of `python3 -m metrics autonomy` and uses its `manual` and `removed` pointers as the edits (BPL-022 is read, not changed). Result lists `edits_without_row` and `rows_without_edit`; a row covers an edit when its pointer equals it or sits under it.

### Run

`python3 -m exceptions append|summary|reconcile REGISTER ...` from this folder, or `PYTHONPATH=services/blueprint` from the repo root (flags in `exceptions/__main__.py`). Exit 0 ok, 1 findings (reconcile mismatch, corrupt or unusable register path), 2 refusal (row or input). Tests: `tests/exceptions/`.

## Tenant icons from the cleaned logo (BRD-008)

`tokens.icons.build_icon_set(tenant_id=..., display_name=..., primary=..., cleaned_logo=bytes|None, scanner=...)` returns the favicon and app icon set (`favicon.ico` 16/32/48, apple-touch 180, 192, 512, maskable 512, 1024) for one tenant, or raises `IconRefused` with a code. Each code has an English and Arabic message under `branding.favicon.refused` (`tokens.icons.MESSAGE_KEYS`). `cleaned_logo` is the file the upload check (SEC-006) has sanitised or re-encoded, never the raw upload (BAU-080).

- **PNG and JPEG:** drawn from the picture itself (transparent margins trimmed, shape kept) on a white tile; the dark tile when fewer of a transparent logo's pixels are lost there. The primary colour is not used.
- **SVG:** simple flat shapes in one fill colour, recoloured on the primary colour: self-closing `rect` and `path` (`M x y`, `L x y`, circular `A`, `Z`) inside the viewBox. Anything the generator would draw differently from a browser is refused.
- **Letter icon:** only when there is no logo or the owner chose it (`monogram_chosen`). It needs `SESHNA_FONT_CAIRO` and `fontTools`.
- **Checks:** the type is read from the content; the file name and declared type are not taken. A PNG or JPEG with data after its end, a cut-off file and animation are refused. A file with a proper end but missing pixel data can be accepted and drawn with that part empty or grey.
- **Limits** (`tokens.icons.Limits`): 2 MB PNG or JPEG, 200 KB SVG, at most 4096 px a side and 8:1, as SEC-018 section 4; 2 s of processor time for PNG and JPEG and 256 MB of memory for SVG, as SEC-018. Different, with the reason: shortest side 128 px (SEC-018's minimum for a mark; its 512 px is for the uploaded logo, which SEC-006 checks); 512 MB for PNG and JPEG (the largest accepted pictures take up to 336 MB); 15 s of processor time for SVG (drawing one takes 2 to 5 s); 20 s of total time (not in SEC-018). Memory is address space, enforced on Linux and not on macOS.

Needs `pip install -r services/blueprint/requirements-icons.txt` (Pillow).

**Still off until SEC-006 and PLT-017:** nothing in the product calls this function. There is no upload route, no upload check, no scanner and no asset storage; the scan port has no implementation (without one every logo is refused), and no tenant's browser tab shows its own icon yet. The call, storing the set under the tenant and recording it are not named in those rows yet. The child process bounds time, CPU and memory and holds no environment; it is not a network or filesystem sandbox. Nothing here limits how many sets one company makes at the same time. The caller holds the share per company, at most 2 at once (SEC-018 section 4), before this is connected. SEC-006 holds it (BAU-093).
