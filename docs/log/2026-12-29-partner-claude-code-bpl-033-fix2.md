# Session log: bpl-033-fix2

Date: 2026-12-29
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: BPL-033
Cross-lane: approved by eldon only as far as his general word on Q-968 goes ("accept what needs accepting", Eldon's side 2026-12-24, not point by point; the partner 2026-12-27, https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8120490804), as in the contract 0.4.2 log of the same day; every line past Q-968 and Q-961 stays open for a founder in ADR-0180.

## Summary
Fix round 2 of the reviews of PR #1164 (engine adapter contract 0.4.2) and PR #1165 (its engine part). Text only; the
adapter's behaviour is unchanged. Section 5.4 now takes in the exception both founders allowed in Q-961 option 1
(settings the adapter names in its own list may be answered applied when the plan lists them before approval; a
"who may see this field" rule or a report filter that nothing enforces is refused), says what of it is not built (no
plan carries the list, nothing shows it, report filters are not refused yet, settings found only by an engine read are
outside it), and says which reason code belongs to what (`unique_or_index`, `unsupported_step_kind`, otherwise
`unsupported_value_type`). The way out for an older site is corrected: a new site from a Blueprint without the list;
the same Blueprint is refused again, and so is taking the relation off.

## Files touched
- contracts/engine-adapter.md: 5.4 "What an adapter blocks", ADP-C-078 and the 0.4.2 changes entry.
- docs/decisions/ADR-0180-adapter-blocks-what-it-cannot-build.md: decision 1, a consequence on what is built of
  Q-961, "Open for a founder" 1 (the way out, the trading template) and 2 (the clash with Q-961 and how the text settles it).
- apps/engine/change_engine/change_engine/adapter/README.md (engine part): the way out for an older site, the trading
  template before this rule, and one line on what a refusal says.

## Decisions
- None by a founder. The Q-961 wording in 5.4 is for Eldon's read (ADR-0180 "Open for a founder" 2).
- Measured on the simulated engine (plan of a sandbox build for Saudi Arabia, VAT registered): the unchanged trading
  template is refused before this stack (five steps) and after it (six, `price_list` added); with the bench
  adaptations it plans and applies on both; a definition built before this rule with `price_list.lines` is refused
  after it at `price_list` only.

## Tokens or cost
Unknown.

## Next step
BPL-033: a contract version that gives the plan a place for the list of settings not written (Q-961 option 1), and the
refusal of report filters.
