# Session log: unblock-eldon-rows

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: GOV-080,WEB-035,WEB-037,WEB-047,DSC-024,DSC-029

## Summary
Checked all 12 `blocked` rows owned by `eldon` on main at `c20021c1`. Four have their stated blocker proven met and go to `todo`; eight stay `blocked`.

## Shared evidence
- ADR-0076 is `Status: Accepted` (PR #557, merged 2026-12-07).
- The capability matrix section 9 is signed by both founders: Eldon at `b451a4e8`, partner at `3595c8af` (committed by sayegh9), both 2026-12-09. The file header still says "unsigned"; it is stale.
- M1's exit is not recorded: BPL-027, BPL-032 and BPL-033 are `doing`, ERP-028 is `todo` (BPL-046 is `done`).

## Flipped to `todo`
| Row | Stated blocker | Why it is met |
|---|---|---|
| WEB-035 | "blocked until its capability-matrix cell is signed and, for engine writes, M1's exit is recorded" | Omnichannel inbox cells signed proof pending; screens on fixtures, no engine write; Depends DSC-022 `done` |
| WEB-037 | same wording | Marketing cells signed proof pending; screens on fixtures, no engine write; Depends BPL-066 `done` |
| DSC-024 | same wording | Omnichannel inbox cells signed proof pending; the messaging contract has no engine write; Depends DSC-022 `done`. Auto-reply stays off (Q-720) |
| WEB-047 | "blocked until ADR-0076 (PR #392) is accepted and its capability-matrix cell is signed" | Both met; payroll cells signed (Egypt and Qatar proof pending); screens only; no Depends. ADR-0076 item 17 builds the rigid-zone tracks last: an ordering note, not part of this row's blocker |

Only the Status cell changed; each row's text and limits stand.

## Still `blocked`
| Row | Stated blocker | What is missing |
|---|---|---|
| WEB-049 | "blocked until M1's exit is recorded (item 18)" | M1; also WEB-046 (`doing`), ERP-028 (`todo`) |
| CMP-051 | cell signed "and, for engine writes, M1's exit is recorded" | cell signed, but it writes stock and ledger effects: M1; also CMP-050 (`doing`) |
| DSC-023 | same wording | cell signed, but its acceptance includes payments contract section 11 (receipt drafts and posting): M1 for that part; also DSC-021 (`doing`) |
| BPL-061 | same wording | cell signed; whether compiling module steps counts as an engine write is not settled, so treated as waiting on M1; also BPL-060, BPL-062 (`doing`) |
| OPR-022 | "is `blocked`, never `doing`, while it hosts" parts (a) and (b), which "wait for SEC-024, PLT-034 and DAT-003" | SEC-024 and PLT-034 `doing`, DAT-003 `todo`; ADR-0091 Proposed |
| SEC-040 | "starts after ADR-0092 (PR #519) is accepted" | ADR-0092 is Proposed: Eldon accepted 2026-12-10, the partner has not. The Q-831 amendment is also owed |
| PLT-039 | "blocked until Q-775 ... is answered" | Q-775 has no recorded answer. PR #508 merged 2026-12-09 with the partner's approval although Q-775 says it stays unmerged, and its premises (ADR-0076 Proposed, GOV-080 blocked) are out of date |
| DSC-029 | "blocked until ADR-0076 (PR #392) is accepted and its capability-matrix cell is signed" | The UAE cell is signed "Release: commit. Launch: excluded in writing"; whether that satisfies item 18 is new question Q-888 |

## Files touched
- docs/PLAN.md: WEB-035, WEB-037, WEB-047, DSC-024 `blocked` to `todo`
- docs/open-questions.md: Q-888

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-035, WEB-037, WEB-047 and DSC-024 are ready to claim. Follow-up outside this change: GOV-080's done condition (both signature lines on main) looks met while the row is `doing`.
