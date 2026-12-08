# ADR-0098: Production eligibility is a go-live precondition; old quotes are re-issued

Status: Proposed
Owner: eldon
Approved by: pending (Founder decision, recommended option applied, PR #505; security review recorded in the BPL-071 session log)

## Context
BPL-071 makes the owner-approval port report `blocksProduction` and makes the build state machine refuse the simulated to live step while it is true (`services/blueprint/build_state/machine.py`). `contracts/build-states.md` did not list that precondition. A quote saved before the stricter rule (partly covered VAT, payroll or WPS counted as fine) can claim production eligibility that the current gap report does not support. This touches compliance (RULES 42).

## Decision
1. The simulated to live row in `contracts/build-states.md` states the precondition: `blocksProduction` false from the owner-approval port. Go-live is the single enforcement point; the quote and owner screens only warn.
2. A quote that claims production eligibility over a blocked row is refused with OA-012 detail `requote`. The owner cannot approve on it; a new quote is issued and approved again. The claim is re-derived from the gap report, never trusted. No version field, no migration.
3. Go-live always uses current eligibility.

## Alternatives rejected
- A quote-interpretation version (field, migration, ADR): more data model for a rare case; fail closed is enough.
- Accepting the block with no named reason: the owner gets an unexplained refusal.
- A separate plan row with the merge waiting: the wording and the code ship together.

## Consequences
A build already past draft with an old quote gets BS-008 at later gates until it is rolled back to draft, re-quoted and approved again. Owners with an old quote over a partly covered statutory row re-quote and re-approve. Tests: `services/discovery/tests/owner_approval/test_oa_bpl071_kinds.py`, `services/blueprint/tests/build_state/test_bs_blocks_production.py`.

## Supersedes
None.
