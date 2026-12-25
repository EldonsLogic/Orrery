# Session log: BPL-017, a warning before approval, withdrawing an approval, and who may say "no personal data"

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-017,BPL-016

## Summary
Eldon's answers to items 56 and 60 of #921 are built, in the store, the factory and the review screens. An existing CI step now refuses a pull request that takes `storesPersonalData` away from true without the named review. Stacked on #1018.

## Files touched
- `services/blueprint/component_request/`: `warnings`, `withdraw`, status `withdrawn`, reopen from it, the mark of the latest version, codes `CRQ-027` to `CRQ-029`.
- `services/blueprint/factory/foresee.py` (new): every reason the factory would refuse a request, with one way out each, from the drafter's own checks. `drafting.py`, `approval.py` and `codegen/gate.py` give all their problems instead of only the first; what they refuse is unchanged.
- `web/app/src/factory/`, `web/app/src/components/factory/`: the warnings above Approve, both approvals, withdraw and open again. Still on made-up records.
- `scripts/check_component_reviewers.py`, `.github/workflows/ci.yml`: the personal-data rule, with the base commit of the pull request.
- `evals/harness/factory_drafting.py`: passes the check to the store.
- Guides of both folders, ADR-0065 (still Proposed), the BPL-017 row.

## Decisions
- No new founder decision. Items 56 and 60 are Eldon's answers on #921 (2026-12-24).
- With a host clock, a request can now be decided or withdrawn more than an hour after the store's last event. Before, the store refused that (`CRQ-014`), so an approval could not have been withdrawn the next day. Without a host clock the limit stays.
- A withdrawal needs one verified reviewer, no founder and no working check, so nothing holds up a stop.

## Checked
See the pull request for the commands and results.

## After the first review (claude-sonnet-5-6, head 62141afe9)
- Two versions of one component that differ in `storesPersonalData` no longer fail later pull requests: a manifest is compared with its own file and version first.
- The store makes one change at a time in one process, so two approvals at the same moment follow the same rules.
- A new component with no valid `origin.source` counts as drafted by an AI. Recommended option on Eldon's general word of 2026-12-24; partner pending (ADR-0065).
- The review page says its records are samples, and the note under a request's id can be read again.

## After the second review (claude-sonnet-5-6, head a5c73d4c1)
- The store lets go of its lock while the model is asked, so a withdrawal never waits for a model. An answer for a request that went on meanwhile (another draft, a withdrawal, a reopen) is thrown away; evidence that came in is kept.

## Tokens or cost
Unknown.

## Next step
The five items left in the BPL-017 row. First the host: it wires the store, the port, the founder list and the warnings check, and keeps the latest marks apart from the records. PLT-040 (partner) serves the screens and needs `warnings`, `seen`, `withdraw`, `reopen` and `approvals`.
