# ADR-0127: Record of the Saudi Arabia and UAE exclusion with its founder-recorded hash

Status: Accepted
Owner: eldon
Approved by: the partner (sayegh9), 2026-12-17 (~15:08Z), relayed on PR #757 by the partner's coordinator, verbatim: "A accept ADR-0127". Eldon's own acceptance text is not recorded in this ADR; it is his PR and his line-by-line review (ADR-0031) stays with him. Accepted on merge; an agent's approval never accepts an ADR.
Excluded markets: SA, AE

Excluded markets approved by: eldon, partner
Excluded markets hash: sha256:1afe2f26e10501096adfdddcaf716e0bb6491938fb08acf67878707e862b7e73

## Context
[ADR-0076](ADR-0076-phase-1-module-scope.md) item 2 excludes Saudi Arabia and the UAE from the sold scope until `SA-release` and `AE-release` pass, and [ADR-0104](ADR-0104-sa-ae-excluded-from-sold-scope-until-release.md) records that exclusion in the header line the phase exit check reads. GOV-088 (a) adds a checked record, `docs/specs/excluded-markets-record.json`: each excluded market must cite an Accepted ADR whose header names both founders as approvers and holds the sha256 of `excluded_markets` in `docs/specs/phase-exit-criteria.json` (`exclusion_record_problems` in `scripts/phase_exit_check.py`, [GATES.md](../GATES.md)). ADR-0104 is Accepted and cannot be edited, so it cannot take those two lines.

## Decision
SA and AE stay excluded from the sold scope until `SA-release` and `AE-release` pass, exactly as ADR-0104 and ADR-0076 item 2 decide. This ADR carries the same exclusion with the two record lines. `excluded_markets` now cites this ADR first for both markets (a criteria change under RULES 48, same markets, same release condition), and the record cites this ADR with the hash printed by `python3 scripts/phase_exit_check.py --exclusion-hash`. Any later edit to `excluded_markets` changes the hash and needs a new record.

## Alternatives rejected
- Edit ADR-0104 to add the record lines: accepted ADRs are never edited.
- Leave the record hash empty: every `--phase` run fails and every SA and AE row blocks its gate.

## Consequences
- A Proposed ADR, or one whose Approved by line says pending, makes the check fail closed: `--phase` runs fail and SA and AE rows (tagged `Market release: SA` or `AE`) block their gates.
- Accepted (Status Accepted, Approved by filled in with who, when and where) makes the exclusion count at gate exits from G0 on.
- Removing a market after its release passes needs a new ADR that supersedes this one and a new record, per GATES.md.
- Plan ID: GOV-088.

## Supersedes
none (carries ADR-0104's exclusion unchanged; ADR-0104 stays Accepted).
