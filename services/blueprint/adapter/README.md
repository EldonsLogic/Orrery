# Fake engine adapter and conformance suite (BPL-025)

Status: draft. Owner: eldon. Contract: [contracts/engine-adapter.md](../../../contracts/engine-adapter.md) (sections 14 and 15); the fake lists contract versions 0.1 to 0.5 with artifact schemas 0.1.0 to 0.5.0. Decisions: ADR-0028 (Accepted), ADR-0187 and ADR-0192 (Proposed).

An in-memory fake of every adapter operation (`capabilities`, `provision_site`, `site_status`, `plan`, `preview`, `apply`, `rollback`, `export_config`, `sync_members`, `health`) and the pytest suite that holds any adapter to the contract. It models behaviour only; **nothing here is evidence about a real engine (UNVERIFIED until ERP-001 and BPL-012 run it on a bench).** Synthetic data only.

## What the fake does
- `apply` and `rollback` run the six stages (acquire, inspect, prepare, execute, reconcile, finalize) with compensation. Each step is journaled before it runs; a failure compensates in reverse order by running the matching step of the stored inverse (same pointer; an initial build has no inverse, so the undo is derived from the journal as contract 5.6.2 says: additions quarantined or disabled, settings set back to the journaled value), then the export hash is compared with the pre-apply hash. Quarantined leftovers of compensated additions stay in `retained`. A missing or wrong inverse step makes the compensation fail (`recovery_required`). A compensation failure, or a failed finalize, leaves the site `recovery_required`, which blocks later `apply`, `rollback` and `plan` (verdict `rejected`).
- Events follow the contract's 8.2 table: a 4.2 refusal emits one `permission.denied`; other refusals before the operation record exists (including `idempotency_conflict` and `concurrent_change` in `acquire`) emit nothing; an apply or rollback rejected in `inspect` returns outcome `rejected` and emits one `blueprint.apply_failed`. After a rollback, `site.applied` names the artifact rolled back to.
- One lock per site; keys are scoped (tenant, operation, key) and bound to the sha256 of the input; plan tokens bind tenant, artifact hash, export hash and adapter version, and expire.
- Tenant comes only from `context.tenantId`. Unknown input keys, a bad context, a bad artifact hash, unknown versions and over-limit requests are refused before anything changes.
- Removal is quarantine; a re-add with the same definition restores the element at its old position with its data. The fake never removes stored data.
- Errors carry no free text; internal evidence stays in the adapter.

## Run
From the repo root (needs `pip install -r services/blueprint/requirements.txt`):
```
python3 -m pytest services/blueprint/tests/adapter -q
```
Each test is named after its item: `test_adp_c_043_...` is ADP-C-043. The harness wrapper in `tests/adapter/conftest.py` validates every response against its schema (ADP-C-001), checks error shape (ADP-C-005) and scans for engine leaks (ADP-C-006) on every call of every test.

## Running the suite against another adapter
Implement `AdapterHarness` ([harness.py](harness.py)) and point `ADAPTER_HARNESS=module:factory` at a zero-argument factory. The suite imports only the harness, the contract schemas and the canonical-hash helper, never adapter internals.
Contract section 15.1 (0.1.2) defines every harness method and its semantics; all are required: a harness that lacks one makes the tests that need it fail, and any skipped test fails the run, so a green run never hides a missing capability. Besides `call`, `fault`, `data_probe`, `auth_probe`, `action_probe`, `events` and `reset`:

| Extension | Used by | Meaning |
|---|---|---|
| `on_lock_held(callback)` | 042 | run `callback` once while the next apply or rollback holds the site lock |
| `advance_time(seconds)` | 034 | move the adapter clock (plan token expiry) |
| `set_site_state(tenant, state)` | 017 | put a site in `provisioning` or `failed` |
| `audit_log()` | 070 | audit records with `auditId` |
| `dropped_data()` | 050 | pointers whose data an operation removed (must be empty) |
| `plan_evidence(ref)` | 050 | the adapter's internal plan evidence (storage statements) for an `evidenceRef` |
| `execution_journal()` | 047, 071 | every step run, in order: `artifactId`, `seq`, `phase` (`execute` or `compensate`) |
| `without_test_hooks()` | 069, 075 | a production-like instance with no fault hooks; refuses pre-binding artifacts (schema 0.1.0, and 0.2.0 when listed) on production when `requires_binding()` is True |
| `requires_binding()` | 075 | whether the adapter refuses a pre-binding artifact on a production site; the one extension with a default (False), since 0.3.0. The whole suite cannot pass with True (its setup applies 0.1.0 samples to production sites): a refusing build runs only `-k adp_c_075`, and a test build with the refusal off (False) runs the whole suite (contract ADP-C-075) |

Asked only of an adapter that lists artifact schema 0.5.0; the base class says "not there" for each, so the harness of an adapter without it stays as it is. All of them are for test builds:

| Extension | Used by | Meaning |
|---|---|---|
| `use_mapping(mapping, revision)` | 080, 083, 085 | the engine mapping that fits this Blueprint revision and each later one, until a later one has its own. The test adapter has one set of mappings for all its sites; an adapter whose sites differ gives each its own |
| `right_probe(role, entity)` | 085 | what a role reaches on the records of an entity, read on the site: `actions`, `closed`, `scope`, or None |
| `open_document(kind, id, status, hours)` | 081, 083 | somebody opens a document, or brings it into another status |
| `kept_record(audit_id)` | 083 | the adapter's own record of the documents that a run counted |
| `add_job(module, id, after_seconds)`, `run_jobs()`, `jobs()` | 080 | a job that the adapter runs for a module; its worker comes by once; the state of each job: `scheduled`, `queued`, `done`, `ended` |
| `lose_member(ref)`, `lost_accounts()` | 089 | the adapter's own record loses a member whose account stays on the site; the lines of its own log about such accounts |

A green ADP-C-074 to ADP-C-076 proves the certification binding on the fake only until the engine adapter lists a 0.3 contract version (ERP-046); before that, those cases on the engine adapter end at `unsupported_contract_version`.

`fault(stage, ...)` stages: `prepare`, `execute` (with `step_seq`), `reconcile` (with `post_condition_id`), `finalize`, `deadline` (the deadline passes during `execute`: the call returns `timeout` after the artifact finished, and a retry with the same key returns the stored outcome). `during_compensation=True` makes the compensation that follows also fail.
`data_probe`, `auth_probe` and `action_probe` take an optional `tenant_id` (default: the harness's tenant).

## Files
| File | Content |
|---|---|
| `fake.py` | The fake adapter: envelope, checks before an operation, the simple operations, test hooks |
| `fake_model.py` | Its lists, errors, pointers and the state of one site |
| `fake_plan.py`, `fake_run.py` | `plan` and `preview`; `apply` and `rollback` with the undo |
| `fake_undo.py` | What an undo would leave of its change (contract 5.7 since 0.4.3) |
| `fake_accounts.py` | Accounts on the site that the adapter's own record has lost |
| `fake_backward.py` | Backward-only references and detached steps (artifact schema 0.4.0) |
| `fake_modules.py`, `fake_mapping.py`, `fake_rights.py`, `fake_documents.py`, `fake_jobs.py` | Module steps, the mapping of each revision, and rights, documents and jobs while a module is off (artifact schema 0.5.0). The fake blocks what the contract leaves to a certified component (`manufacturing`, `projects` that bills hours); the cases on those run on a test build that lets them through, `../tests/adapter/module_build.py` |
| `contract.py` | Canonical JSON, hashes, schema loading (shared by fake and suite) |
| `harness.py` | `AdapterHarness`, `FakeHarness`, `make_harness` |
| `testkit.py` | Contexts, sealed artifacts, an initial-build artifact, derived artifacts, call helpers |
| `../tests/adapter/` | The suite, `golden_export_hashes.json` (ADP-C-060) and `test_fake_selfcheck.py` |

## Stand-ins and known gaps
- `testkit.initial_build` stands in for the compiler (BPL-004): one step per Blueprint element, built from `contracts/examples/blueprint-trading-minimal.json`, so the samples (which start at revision 1) have a site to apply to.
- The fake declares `role.*` kinds `gated` and `binding.*` kinds `unsupported` so ADP-C-028 is exercised; `PROTECTED` entities (`general_ledger`, `user_account`) are a fixture list (open question 6 in the contract).
- The `exportedProperties` keys are the contract's (5.1; the Blueprint `i18n` settings are keyed `settings_intl`); the property lists inside them are the fake's own. `golden_export_hashes.json` depends on these lists; ADP-C-060 needs them agreed with the real adapter (open question 16.3).
- Not modelled: signature verification, real deadlines, real concurrency (the lock hook stands in), `state_in_use`, `multi_statement`.
