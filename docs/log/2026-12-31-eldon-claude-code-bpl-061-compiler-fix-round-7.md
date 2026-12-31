# Session log: bpl-061-compiler-fix-round-7

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W52 for coordinator coord-1231-0343)
Plan IDs: BPL-061

## Summary
Short text round on #1206 after the read at ab2757482 (Claude Sonnet 5.6: two Mediums, both wording). No code changed.

## Files touched
- contracts/engine-adapter.md: two paragraphs of 5.9.
- docs/open-questions.md: Q-1036.
- services/blueprint/tests/adapter/test_adp_members_events.py: one failure message.

## Findings
- Medium 1, fixed. Removing or suspending a member is a write of its own (ADR-0087 section 3); taking a role away can share its version with giving another (section 6). The requirement in 5.9 now also covers one approved change that takes role X and gives role Y to the same person. The two lines on `delta` and `full` agree.
- Medium 2, fixed. Q-1036 says what one `confirmed_version` means for answer A, and that C has the same consequence. Read by the author: B changes how a sync is confirmed too, so the row says of all three that they need a new ADR and a security review.
- Infos, fixed: the ways out for an only Owner, what a reconciliation leaves open, the failure message, and that no check enforces the hold on going live.
- Read by the author: a second Owner counts only once the sync of the appointment is confirmed (ADR-0087 section 6), so that way out can be held up by the same fault. The row says so.

## Tests
See the pull request.

## Security look (by the author, before the push)
Text only. The gap is described wider than before and still blocks going live by its words.

## Tokens or cost
Unknown.

## Next step
Q-1036 needs both founders before the sync part of the role store is built. The 0.5.0 entry in section 18 of engine-adapter.md names only the case of another member; Q-1036 has both.
