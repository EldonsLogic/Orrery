# Session log: cmp-047-second-review-1050

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Fixes for the second security review of PR #1050 (Claude Sonnet 5.6, at `0ca0841d`, RULES 42 PASS, 3 Low), and for the last Low of #1008, which is fixed here so that #1008 stays as reviewed.

## Findings and fixes
- Low: the pin history was checked for gaps only. Now every pin in it must be of this company and market, every signed pin of the same pack, and the last one must be the current pin. Otherwise nothing moves. A draft may be of another pack, because a sandbox company can try one before its first signed version, and drafts count for nothing here.
- Low: ADR-0152 (Proposed) point 5 promised a way back for a company on its first version. It now says what ADR-0093 says.
- Low: the refusal `version_never_live` carried an English sentence. It is a code with the list of versions now.
- Low of #1008: no test turned red when a roll-back did not write its own time. There is one now, with a schedule that was held and released before.
- A clock that is set back could hide a roll-back from a newer schedule. The time of the stop is now never earlier than the newest completed schedule of the market. The README says what is left: a new schedule can look older than an earlier stop, and then it refuses.

## Tokens or cost
Unknown.

## Next step
CMP-047: `rollback_pin` after #1014, the event type after #1006, then what the README lists as still open.
