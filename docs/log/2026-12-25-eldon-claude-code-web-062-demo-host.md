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

## Taken in during the day
- From the review of #1081: the check from the second network comes right after the first one, with no restart in between.
- From the partner's answer on #950 (2026-12-25), as the coordinator passed it on: the demo gets a project of its own in the company's account at Google Cloud, on the partner's side. Nothing is created before the partner has agreed the price. Part A of the runbook now says what the partner does once and what Eldon does, and names each step that needs more than the rights of a project's owner.
- The partner's question what really limits the cost: a cap on what the front door sends in a month, 200,000 MB, counted in the kernel (`demo-firewall`) and kept across a restart (`demo-watch`), and a limit on the speed. The try covers both. The other limits stand in part D of the runbook.
- From the price sheet of the same day (outside the repo): the Standard network tier, lower quotas for the project (A2 of the runbook), the speed of the disks of the faster machine.

## Measured on GitHub's test machine (run 51769842134, 4 cores, the processor was not written down; not the host)
- The sign-in page is 19 files, 1.2 MB. Ten browsers that ask for all of it at the same moment have it after 2.0 seconds at 50 Mbit/s, 1.0 at 100, 0.6 at 200 and 0.4 without a limit. So the limit is 100 Mbit/s and not the 50 of the price sheet.
- Ten judges at once (`load_check.py`), without and with that limit: approve the plan, worst 5.9 and 5.8 seconds; first look at the company, worst 11.7 and 11.9. All ten came to the end both times.
- The same files half an hour later on another test machine (run 51772568393): worst first look 17.7 seconds without and 18.4 with the limit, all ten at the end. The ten browsers took the same time as before.
- With the processor written down (run 51775419382, AMD EPYC 9V45, 4 cores): worst first look 10.9 seconds without and 10.1 with the limit, worst approval of the plan 4.4 and 4.1.
- This says nothing about the host. The coordinator reports a failed run of the same day on a slower test machine (AMD EPYC 7763). So the try now prints the processor beside each time and passes no judgement on it, and part C of the runbook asks for three runs in a row on the real server.

## The cap on traffic, tried
Run 51772568393: half used, one message; nearly used up, the site closes by itself after a minute with its sentence and one message; with 1 MB left the kernel lets 0.98 MB through and then nothing; it stays shut after a restart of the firewall and of nginx; ssh and a restart of the demo work meanwhile; `demo-watch open` and a new month open it; nginx does not start while nobody counts. One other proof of that run failed: a visitor's address in the log. The try itself had asked for ssh from a visitor's address. At Google the firewall lets nobody but Google's tunnel reach that port, so the try now asks from there. Run 51775419382 (C4 at 9c3ba9e40): all 71 proofs passed, those after the restart of the machine among them.

## Tokens or cost
Unknown. No AI call: the try talks to the stand-in.

## Next step
WEB-062: the security review of this part.
