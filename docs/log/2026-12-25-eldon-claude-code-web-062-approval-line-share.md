# Session log: web-062-approval-line-share

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
The findings of the partner side's two reviews of the demo's service (PR #1076, head 4225b40b) are closed.

## Files touched
- services/studio/online.py: a decision is paced and refused on its face before it takes a place; the line knows the address; the same decision twice answers OA-007; `_stream` asks for JSON; `/healthz` makes one look by key
- services/studio/pace.py: one address has 10 of the 12 places for approvals
- services/studio/decide.py: `refused_on_face`, the part of `precheck` that needs no plan
- services/studio/tests/: tests for each
- services/studio/README.md, docs/decisions/ADR-0141-online-judge-demo.md: the share; item 6's signing-out part still needs the partner's yes; the address digest is called pseudonymous

## Decisions
- The address digest stays in `spaces.source`, because the limit of 1 dollar per address and day reads it; ADR-0141 item 11 says it is pseudonymous (partner: pending).

## Tokens or cost
Unknown.

## Next step
An independent read of this commit, since its writer also reviewed the head before it (WEB-062).
