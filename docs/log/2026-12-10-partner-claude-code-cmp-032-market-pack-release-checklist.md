# Session log: cmp-032-market-pack-release-checklist

Date: 2026-12-10
Author: partner
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: CMP-032

## Summary
Wrote the blank market-pack release checklist template (CMP-032) and linked it from the country pack framework. Builder sub-agent session from main `6660450b`; the coordinator commits and pushes.

## Delegated task and brief
CMP-032 builder: a reusable template a founder fills per market (Saudi Arabia, UAE, Egypt, Qatar) before a market pack is released, covering legal and accounting scope, e-invoicing, data processing, evidence, accountant review and operational controls, with the rigid zone (RULES 21) and native-speaker Arabic review (RULES 32). Each item states its evidence and signer. Gate and phase-exit criteria must not be restated; no regulation fact without a source.

## Files touched
- docs/compliance/market-pack-release-checklist.md: new template. Eight sections (scope S1-S7, e-invoicing E1-E6, data processing D1-D5, evidence V1-V5, rigid zone R1-R6, Arabic review A1-A4, accountant review C1-C4, operational controls O1-O6), release record and sign-off tables.
- docs/compliance/country-pack-framework.md:73: one link line in section 5.
- docs/log/2026-12-10-partner-claude-code-cmp-032-market-pack-release-checklist.md: this log.

## Decisions
- None new. The template links to [../GATES.md](../GATES.md) for gate criteria, to the loader's production checks in the framework, to the tenant release checklist, and leaves the real-data entry and live-posting checklists to LEG-019.
- The template states no regulation facts, so it cites no external sources.
- Template rule "not released while any row is blank or FAIL" applies to this checklist only; it is not a gate criterion.

## Advisor
Advisor calls: 1 (before done). Fixed from it: rows S1, S7, E3, D4, D5, A2 and C3 reworded so they ask for pack evidence and do not echo gate wording, checked against `docs/specs/phase-exit-criteria.json` and the open PR #512 diff (which adds market-release entries, so the template now says it does not add a market to the sold scope); `certification.founder` and `certification.reviewedBy` now name their files (`evidence.json` and `manifest.json`); the copy filename was checked against the hygiene name rule.

## Checks
- `python3 scripts/check_repo_hygiene.py`: OK.
- `python3 scripts/check_docs.py`: 0 errors, 1 warning, in another session's log (broken link to ADR-0105), not from this change.
- `python3 scripts/scan_secrets.py`: 0 hits.
- Every relative link and heading anchor in the new file resolves (checked with a one-off script).
- No code changed and no test reads the changed documents, so no test suite was run.

## Open items
- No filled copy exists for any market; nothing is released or passed by this change.
- PLAN.md status for CMP-032 not edited (outside owned paths).
- RULES 42 may apply because the path is compliance; the coordinator decides on the security review.

## Tokens or cost
Unknown.

## Next step
Coordinator: commit, open the PR, get a different-model review, set CMP-032 status in PLAN.md.
