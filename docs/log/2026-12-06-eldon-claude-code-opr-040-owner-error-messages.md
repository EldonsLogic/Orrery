# Session log: opr-040-owner-error-messages

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-040

## Summary
Wrote the owner-facing error and refusal message catalogue (OPR-040): nine classes (role, second approver, period closed, not found, opted out, busy, limit reached, fallback, record final), each with English and Arabic text, i18n key, next step and a log-only reason code, mapped to the existing ADR-0036 catalogue entries. Arabic is unreviewed.

## Files touched
- docs/specs/owner-error-messages.md: new spec
- docs/PLAN.md: OPR-040 set to doing (owner eldon)

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
Arabic speaker review of every string; a catalogue version bump for the new entries (own plan row); then set OPR-040 done once reviewed.

## Addendum: founder decisions (recommended option applied)
- Finding (b): the OPR-040 row text now says Tool API domain errors come from the ADR-0036 catalogue and the chat-level `errors.owner.*` keys belong to the chat error table; ADR-0036 stays for Tool API domain errors.
- Finding (a): the row that replaces the existing chat keys is OPR-043 (Operate, G2, depends OPR-040).
- Finding (c): the tenant-period AI allowance reason (PLT-021) is accepted as proposed; the spec says so and the partner is asked in the thread.
