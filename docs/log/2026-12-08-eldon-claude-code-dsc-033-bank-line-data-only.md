# Session log: dsc-033-bank-line-data-only

Date: 2026-12-08
Author: eldon
Tool and model: claude-code (Claude Opus 5.5)
Plan IDs: DSC-033

## Summary
Applied the partner's finding-7 decision on #601: an imported bank-statement line is data only until a person matches it; main merged in first.

## Files touched
- contracts/business-operations.md: section 5 paragraph (data only, verbatim decision), BO-C-068 in section 10, section 11 item 10 (no match operation in 0.2.0).
- contracts/business-operations-conformance.json: BO-C-068 (the import's only effect is the line record; agent import and agent payment refused; agent-approved payment is approval_required and stores nothing).
- docs/architecture/record-ownership.md: 6.5 rule 1 no longer calls the import a posting.

## Decisions
- Partner (sayegh9) 2026-12-08 on #601: "Imported bank-statement lines (#601): Data only until a person matches it, because a person always approves money entries."

## Tokens or cost
Unknown.

## Next step
Which operation carries a person's match (contract section 11 item 10) needs a minor version, an ADR and a security review. contracts/tests 498 passed; a mutation adding a posting ref to the import fails only BO-C-068.
