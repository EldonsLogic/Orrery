# ADR-0165: LEG-026 is a Saudi market-release row and DSC-029 a UAE one

Status: Proposed
Owner: eldon
Approved by: pending (Eldon and the partner, sayegh9)

## Context
[ADR-0076](ADR-0076-phase-1-module-scope.md) item 3 makes the Saudi and UAE rows market-release criteria, and [ADR-0127](ADR-0127-excluded-markets-record-sa-ae.md) records that both markets are excluded from the sold scope until their release passes. Two open rows serve one of these markets only and carry no tag, so gate exits for Egypt and Qatar still wait for them. LEG-026 is the live ZATCA portal test by a registered Saudi taxpayer (gate G2). DSC-029 is the UAE e-invoicing connector adapter, which its own row calls a UAE market-release criterion (gate G3).

## Decision
LEG-026 is a market-release row for Saudi Arabia only. DSC-029 is a market-release row for the UAE only. The rows keep their gate, owner, status and other wording.

Market tag: LEG-026 -> SA
Market tag: DSC-029 -> AE

## Alternatives rejected
- Leave the rows untagged: the G2 and G3 exits for Egypt and Qatar would wait for a Saudi portal test and a UAE connector.
- Split the rows: each serves one market, so there is no Egypt or Qatar part to split out.

## Consequences
- Once this record is Accepted, the G2 exit no longer waits for LEG-026 and the G3 exit no longer waits for DSC-029.
- SA-release needs LEG-026 done and AE-release needs DSC-029 done ([GATES.md](../GATES.md)).
- While this record is Proposed, the market tag guard refuses the two tags and CI fails on the pull request that adds them.
- Other open rows that serve one of these markets are outside this record.
- Plan ID: GOV-088.

## Supersedes
none
