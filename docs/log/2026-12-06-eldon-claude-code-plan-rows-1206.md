# Session log: plan-rows-1206

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: GOV-086,SEC-032,PLT-049,OPR-015,OPR-039,OPR-042

## Summary
Drafted plan rows for the follow-ups of Eldon's line-by-line reviews of #468, #518 and #528, and marked GOV-086 as superseded by DSC-027 (#513), blocked until that merges.

## Files touched
- docs/PLAN.md: GOV-086 marked blocked on DSC-027 (superseded by it, PR #513); new rows SEC-032, PLT-049, OPR-032 to OPR-039
- docs/PLAN.md: also BPL-083 (draft.py fullmatch, #480), WEB-054 (formModel hidden field), QA-038 (phase_exit_check), BPL-084 (build-states precondition, Tier 3, #505 finding 2)
- docs/log/2026-12-06-eldon-claude-code-plan-rows-1206.md: this log

Already covered, no new row: #468 item 16 (PLT-044 in #468), #468 Q-261 chat cutover (OPR-022 in #468), #528 caller migration (OPR-031 in #528). Note: PLT-044 is used by three different rows in open PRs (#468, #490, #512/#530); someone must renumber before they merge.

## Decisions
- None.

## Tokens or cost
Unknown or approximate, if known.

## Next step
OPR-032 to OPR-037 and OPR-041 are blocked until PR #518 (OPR-015 slice 1) merges; SEC-032, PLT-049 wait for PLT-036 (#468); OPR-038 and OPR-039 wait for OPR-029 (#528). Resolve the PLT-044 duplicate ID. Founder decision: name the Operate runtime wiring row for OPR-039.

## Addendum: DSC-030 and CMP-063
- DSC-030 (refuse every default-ignorable code point in the business-operations contract, PR #513 delta item 7, Tier 3) and CMP-063 (PR #503 scheduler.py docstring line 12 wording, Tier 1). Checked: no row, PR or branch uses either ID or topic. Both owner eldon, Depends `-` with the start condition stated in the row text (the PRs are unmerged).

## Addendum: partner review fixes (fix-w5)
- Merged main (kept both sides of the PLAN conflict). GOV-086 stays blocked on DSC-027; OPR-032..037 depend on OPR-015; PLT-049, OPR-038, OPR-039, QA-038, DSC-030 blocked; BPL-084 depends on BPL-071; CMP-063 on CMP-053.
- OPR-032 audit recovery Tier 3; OPR-035 split (OPR-041 ClaimStore, OPR-035 real store with PLT-011, partner decision 2026-12-06); OPR-039 needs ADR and security review (RULES 42), wiring row OPR-004 named provisionally.

## Addendum: round 4 fixes (fix-r4)
- OPR-032 to OPR-037 and OPR-041 now depend on OPR-010 (not OPR-015), blocked, each naming the OPR-015 slice it precedes. ClaimStore row renumbered OPR-040 to OPR-041 (OPR-040 is used by #542 and #552); chat-id row renumbered PLT-048 to PLT-049 (PLT-048 is used by #473). OPR-039 no longer names OPR-004 (that is tool permission enforcement); wiring row left for the founders.

## Addendum: founder decisions (recommended option applied)
- OPR-039 wiring row: new Operate row OPR-042 (runtime wiring of the `RPT-` error codes, Eldon's own, blocked until OPR-029 merges). OPR-039 now depends on OPR-042 and names it.
- Slices confirmed: OPR-035 precedes any metering slice of OPR-015; the ClaimStore row OPR-041 precedes the first real adapter of OPR-015.

## Addendum: current next step (supersedes the Next step section above)
- The OPR-039 wiring row is decided (OPR-042); nothing is left for the founders to name. Open: OPR-032 to OPR-037 and OPR-041 wait for PR #518 (OPR-015 slice 1); SEC-032 and PLT-049 wait for PLT-036 (#468); OPR-038, OPR-039 and OPR-042 wait for OPR-029 (#528); the PLT-044 duplicate across #468, #490, #512 and #530 is outside this PR.

## Addendum 2026-12-07: rows removed under RULES 53 (fix findings in the same PR)
Eldon's standing rule of 2026-12-07 (GOV-093): a finding is fixed in the PR where it was found; a row stays only when the work cannot fit there. Removed from this PR:
- DSC-030: duplicate of DSC-031 (already on main, same default-ignorable code points, same contract).
- OPR-032, OPR-033, OPR-034, OPR-035, OPR-036, OPR-037, OPR-041: duplicates of the "owed" list in section 13 of `docs/product/opr-015-messaging-channel.md`, which the later OPR-015 slices must close; OPR-015 (doing) now names each item, the Tier 3 audit-recovery note and the partner's PLT-011 decision of 2026-12-06.
- OPR-038: fixed inside PR #528 (OPR-029, open), where it was found.
- QA-038: fixed inside PR #530 (GOV-092, open), which already changes `scripts/phase_exit_check.py` and adds the ADR validator.
- CMP-063: one docstring line, fixed inside PR #527 (CMP-059, open), which already changes `services/control-plane/packupgrade/scheduler.py`.
Kept: SEC-032, PLT-049 (PR #468 is already past 800 lines), OPR-039 (needs OPR-042's wiring first), OPR-042 (would take #528 past about 400 lines), BPL-083, WEB-054, BPL-084 (source PRs merged or the file is outside the source PR; small fix PRs follow), GOV-086 (hygiene).
- Also removed (2026-12-07, coordinator dispatch): BPL-083, WEB-054 and BPL-084. Each will be fixed in its own small PR, which adds its row as done.
