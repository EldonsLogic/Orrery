# Session log: erp-046-last-check

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: ERP-046

## Summary
The recovery run book now says what `export_config` is: the adapter's own record, saved only when a run finishes, not a
read of the engine. Case A therefore needs hand checks on the engine, driven by the execution journal, and case C says
when a hand undo cannot bring the record back to base. The held workflow replacement case is rewritten as short steps:
read before the delete, copy first, the delete command, the audit row update with its row count and old status, where
each value comes from, and who settles a held row (the five Lows of the review of #1232 and our one).
A build that switches the pre-binding refusal off now says so once, as a warning; a build that keeps it on, or is
refused, says nothing. One more check on components at production sites; the contract sentence follows with Eldon's
side. On a production site each part also lists the components the site already runs: the forward part what the
site's record holds plus what its steps add, less what they disable; the inverse part what the site holds after the
undo. Missing: `component_not_eligible` with that part's list as pointer (`/components` or `/inverse/components`),
before any handler, for plan, preview, apply and rollback. A record of components that cannot be read is refused.
Fix round 1 (review of #1239): the check reads each step where the step runner writes it, through one function both
use, and refuses a step it cannot read that way; a definition put at a component, entity or binding carries the key
its pointer names, a module step writes below `/modules` only, and a step kind that names no component does not write a
whole component, entity or binding; the components the site runs include those an entity binds and the e-invoicing
component, and a binding is keyed by its component alone; a finished apply or rollback sent again with the same key
and input gets its stored outcome before the check on what the site runs; the run book case is split into a record
that cannot be read and a part that does not cover what the site runs.

## Files touched
- docs/runbooks/adapter-recovery-required.md: preconditions (hand checks on the engine); step 2 (what the journal and the
  stored outcome can and cannot show); step 3 (the export is the adapter's record, and what it holds after each way a
  run can end); cases A, B and C; the stopped compensation case (a rollback stopped before finalize goes to the engine
  owner or a restore) and the field order paragraph (no longer rely on the export alone); the held workflow replacement
  case as ten steps; step 6 and Verification (hand checks recorded, journal rows counted before the re-run).
- apps/engine/change_engine/change_engine/adapter/engine.py: one warning in the constructor, after every refusal, when
  the pre-binding refusal is off (no tenant, no store path); one more check on components at production sites
  (`_check_eligibility`, `_named_components`); each part also lists the components the site already runs
  (`_held_components`, `_components_after`).
- apps/engine/change_engine/change_engine/tests/test_erp_046_component_binding.py: the warning is written once when the
  refusal is off, never when it is on or when the build is refused (red without the change; red with the warning moved
  before the refusals). The new check on components: its refusals for each step kind, forward and inverse, for every
  operation; references of the wrong shape; a test that walks the artifact and Blueprint schemas against the adapter's
  kind lists. The no-write kind tests use a component id an artifact can list (`core.widget`) and list it in both
  parts. The components the site already runs: refused when a part leaves one out (forward, inverse, both; empty or
  short list; every operation), on a rollback of the applied artifact too, and with a record that cannot be read; a
  change that keeps a component that lost its level; a retry with the same key gets its stored outcome; what our
  compiler makes for production: the initial build and a field change plan, apply and roll back, and a change that
  adds or removes a component is refused at plan for its component steps (`unsupported_step_kind`) only.
- Same test file, fix round 1: the check on plan, preview, apply and rollback, forward and inverse, on the test build
  and on the production build; two tests that run the step runner over several hundred step shapes, one requiring the
  check to name each component the runner writes or refuse, one requiring each component the record holds after the
  step to be one the check counted as run; the bound and the e-invoicing component count as run, and a record whose
  bindings cannot be read is refused; a change that drops a bound component with its bindings still plans; a same-key
  retry gets its stored outcome first, other input or a new key is refused; a run still in progress is checked as
  usual; only apply and rollback look up a stored outcome.
- docs/runbooks/adapter-recovery-required.md: one case for `component_not_eligible` on a production site: what each
  pointer means; a record of components that cannot be read (what to stop, export both rows first, a read-only check,
  who decides); a part that does not cover what the site runs (a lost level goes back through the registry). The
  check query ran on the adapter's test store only.

## Checks
- Fix round 1: binding file and rule replacement file 733 passed; both shared suites 438 passed, 1 xfailed each; the
  whole engine test folder 6125 passed, 96 skipped, with the same real-bench collection errors and render worker test
  as below (that test passes alone); the real-bench case file 10 passed and the studio engine test 6 passed. Each
  guard of this round taken out once in a copy: tests red. The run book query ran on the test store against a good
  record and three damaged ones and agreed with the adapter each time.
- Binding file and rule replacement file: 675 passed. Shared conformance suite on `make_harness` and on
  `make_frappe_harness`: 438 passed, 1 xfailed each. The whole engine test folder: 6067 passed, 96 skipped; the
  real-bench modules fail to collect in a whole-folder run and one render worker test fails there (its fresh process
  cannot import the engine), as on the unchanged base; that test passes alone. Sixteen guards of the step check and
  seventeen of the check on the components the site runs taken out one at a time: each turns tests red.
- Joined with #1233 at fix round 1 (5109309ca) and with #1215 at 4b0f45ed3: both merge without conflict. On the join
  with #1233: binding, rule replacement and its own adapter test files 872 passed, 9 skipped; both shared suites 438
  passed, 1 xfailed. On the join with #1215: binding and rule replacement 675 passed; both shared suites 1030 passed,
  13 xfailed; compiler tests 872 passed.
- The run book statements were checked against the code: `tabChange Engine Audit` (`name` is the deployment id of the
  main row, `doctype`, `status`), `tabWorkflow` (`document_type`, `is_active`), the held-row refusal on a record type
  (`PREPARED` or `RECOVERY_REQUIRED`), the journal written after a step took effect, the record saved at finalize. The
  copy and delete commands are not run on a bench (UNVERIFIED in the run book).

## Decisions
- One more check on components at production sites, as the coordinator decided; no contract file is edited here.
  R-036 stays open.

## Tokens or cost
Unknown.

## Next step
- ERP-046: the two ADR-0106 items now stand on ERP-053 with Eldon's side; the coordinator closes this row.
- Eldon's side: the contract sentence for both rules (each step's components listed; each part also lists the
  components the site already runs, pointer `/components` or `/inverse/components`). The compiler refuses every change
  on a revision that holds a component below its environment's level, the change that disables it too.
- The adapter README sentence for this rule follows once #1233, which changes that README, is merged.
