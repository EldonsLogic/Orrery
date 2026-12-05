# Session log: cmp-050-pos-vendors

Date: 2026-12-04
Author: eldon
Tool and model: claude-code
Plan IDs: CMP-050

## Summary
CMP-050 research note written: ETA does publish an approved POS supplier list (PDF), but its text could not be read, so no vendor is named; Qatar has no found POS regime and thin vendor evidence.

## Files touched
- docs/research/cmp-050-pos-vendors-egypt-qatar.md: new research note with sources
- docs/PLAN.md: CMP-050 row set to done
- this log

Checks: GOV-078 merged in #392 (2026-12-03); no open PR carried CMP-050 at start.

## Decisions
- None. Finding for a later ADR: ADR-0076 item 25 says no ETA list was found; one exists. Under ETA's model the taxpayer is the issuer, which challenges the CMP-050 "named issuer" wording.

## Tokens or cost
Two researcher subagents, about 72k tokens together.

## Next step
Someone opens the ETA supplier PDF and the two encrypted ETA PDFs in a viewer and transcribes the vendors; ask ETA whether ERP software needs approval; check GTA and the Qatar gazette (see section 6 of the note). CMP-051 stays blocked on its own sign-off.
