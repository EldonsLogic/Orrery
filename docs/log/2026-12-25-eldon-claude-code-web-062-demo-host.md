# Session log: web-062-demo-host

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
Part C4 of the online demo: the server's setup as reviewed files, and a try of all of it on a Debian 13 machine inside a GitHub runner before anybody creates a server.

## Files touched
- services/studio/host/ (new): the files of the server, `install.sh`, the runbook, the checks of the front door and the try.
- services/studio/tests/test_host.py (new).

## Decisions
- ADR-0141 (accepted, #943), item 10: one container in Frankfurt. Google Cloud is Eldon's choice (2026-12-25). Nothing was created there.

## Tokens or cost
Unknown. No AI call: the try talks to the stand-in.

## Next step
WEB-062: the security review of this part.
