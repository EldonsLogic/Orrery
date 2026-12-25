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
- docs/legal/licence-register.md: Debian and the packages the server takes from it.

## Decisions
- ADR-0141 (accepted, #943), item 10: one container in Frankfurt. Google Cloud is Eldon's choice (2026-12-25). Nothing was created there.

## What the tries on GitHub showed
Draft #1084 (tests only, never merged) carries the workflow. A second image in a workflow waits for the partner's word on the base image rule (#950).
- First run (51761027160): the check of the scripts stopped it. Names in the try changed.
- Second run (51761816692): 43 of 45 proofs passed. **The front door** answered a request that used our name in the handshake and another one inside with nginx's own 404; now it hangs up. **The place of the secrets**: the test looked at the rights of the files alone and not at the folder around them; now other users try to open them. After the restart of the machine the try looked before Docker was up; now it waits.
- Third run (51764434476, C4 at b2e386d36): all 54 passed, those after the restart of the machine among them. It showed that Debian's containerd already closes the folder of its copy, so a line that closed it again came out.
- #1081 at 2ffb62787 is in: its check of invented addresses and of a second network runs in the try, once more with a front door that hands on what a visitor wrote, which it must find out.
- Compared with the first text of the runbook: the server's files are copied and not pasted; the data disk is mounted by Google's name for the device, which stays right after a restore; the load run comes before the checks that type wrong passcodes, because these leave only the right passcode for 15 minutes.

## Tokens or cost
Unknown. No AI call: the try talks to the stand-in.

## Next step
WEB-062: the security review of this part.
