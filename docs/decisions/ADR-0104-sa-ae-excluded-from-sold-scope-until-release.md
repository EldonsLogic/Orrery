# ADR-0104: Saudi Arabia and the UAE excluded from the sold scope until their release passes

Status: Accepted
Owner: eldon
Approved by: Eldon 2026-12-08 (in chat with his coordinator), and the partner (sayegh9) 2026-12-08 on PR #512: "Accepting the market-release decision record (ADR-0104) for #512, i accept". Accepted on merge; an agent's approval never accepts an ADR. The status line says exactly Accepted because the phase exit check reads it (`_adr_accepted`).
Excluded markets: SA, AE

## Context
[ADR-0076](ADR-0076-phase-1-module-scope.md) item 2 already decides that Saudi Arabia and the UAE are excluded from the sold scope until their release criteria (`SA-release`, `AE-release`) pass. GOV-088 lets the phase exit check skip a plan row tagged `Market release: SA|AE` only when its market is in `excluded_markets` of [phase-exit-criteria.json](../specs/phase-exit-criteria.json) and the cited ADR is Accepted with a header line `Excluded markets: <codes>` (`scripts/phase_exit_check.py` `_adr_accepted`, [GATES.md](../GATES.md)). ADR-0076 is Accepted and has no such line, and accepted ADRs are never edited, so the exclusion has no record the check can bind to (fix-check of PR #512, finding N1).

## Decision
This ADR records ADR-0076 item 2 in the structured form the check reads: SA and AE stay excluded from the sold scope until `SA-release` and `AE-release` pass. It adds no new design. `excluded_markets` cites this ADR first. While this ADR is Proposed, the check fails closed: SA and AE rows keep blocking their gates. The exclusion takes effect only when both founders accept this ADR in writing.

## Alternatives rejected
- Edit ADR-0076 to add the line: accepted ADRs are never edited.
- Remove SA and AE from `excluded_markets` for now: also a criteria change, and it drops the written binding instead of completing it.

## Consequences
- Accepting this ADR (Status Accepted, Approved by filled in) makes the SA and AE exclusion count at gate exits.
- Removing a market after its release passes needs a new ADR that supersedes this one, per GATES.md.
- Plan ID: GOV-088.

## Supersedes
none (records ADR-0076 item 2; does not change it).
