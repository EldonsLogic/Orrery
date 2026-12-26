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

## The first review (at 811d7a7a0: no Blocker or High, five Medium, five Low) and what came of it
- **M1, the base.** #1081 at e6a1e76b1 is in. Its `check_proxy.py` asks for the change of network itself; the try makes that change for it and runs the whole check. The uptime mail looks for `{"ok": true}` with both brackets, which is missing while the stand-in for the AI is on.
- **M2, the memory.** nginx keeps up to 300 KB for each request under way, and HTTP/2 puts 128 of them on one connection. Now 16 on one connection, 200 for one address, 3,000 in all, which is 900 MB at most. HTTP/2 stays on: ten judges behind one address have 160 requests under way at most. Requests to the pages may bring 1 KB.
- **M3, the month.** One address gets 2,000 MB in 24 hours, counted in the kernel, in memory only. The owner gets one message, without the address. The runbook shows who had how much, and how to shut an address out or give it its share back.
- **M4, the way out of the container.** Names change their addresses, so a list of addresses would not hold, and "port 443 only" would leave the whole internet open. So the container has no way out of its own. The kernel hands all it sends to port 443 to nginx on the server, and nginx reads the name in the TLS handshake and passes on two: the AI provider and the host of the owner's messages, which it looks up itself. The container looks up no name. What nginx sends for it counts into the month's 200,000 MB. Rejected: a proxy program of its own (one more program to keep up to date), and a list of the provider's address ranges (the host of the messages has no fixed one).
- **M5, "Stop now"** is the first page of the runbook. `demo-watch close` shuts the front door and stops the container; `demo-watch open` starts it with the newest secrets and opens when it answers. Only a person opens it again: a restart of the server or a new month does not.
- **L1** the watch asks the service every minute, so it deletes old words also while the site is closed. **L2** the closing page is a small page of its own, with the Arabic line from right to left; looked at in a browser, also as wide as a phone. **L3** tests for the TLS versions and the hidden version. **L4** nginx does not start before our own settings are there. **L5** the runbook sets the count on a new server so that the watch cannot write over it.
- **The two weak proofs.** Which secrets a start fetches is now written down and compared, once for a start as with judges and once for the load run. A stand-in for the service answers with 13 MB to a slow reader; nginx writes no file, and it does write one when our lines are taken out.
- 56 rules of this round were broken on a copy, one after the other. Three changes of the two checks went unnoticed; the tests for them are there now, and these three and six more were found out.

## The tries after the first review
- Three runs stopped at the first setup, each for a mistake of ours that no test on the Mac could see: `day` is a word of nft's own and no name for a list (run 51786571221); nft wants a `;` before a closing bracket on the same line (run 51794137861); a line of `sed` left the first part of `nginx.conf` without its last bracket (run 51799500571). Now the try asks nft to read the rules before anything else, stops at once when the setup fails, and a test runs the lines of `install.sh` that write `nginx.conf`.
- Run 51800617493 (C4 at 5b38e2017, on #1081 at e6a1e76b1): all 104 proofs passed, 96 of the whole try and 8 after the restart of the machine.
- Run 51803523196 (C4 at e2aa46c83, the same files): 103 of 104. "What the container sends counts" failed: 19,545,831 bytes had left the server and 19,529,089 were counted, so the count was right, but the proof wanted 20,000,000 and measured while the last half a megabyte was still on its way. Now the container waits until the other side has all of it, and the count is compared with what left.
- **Memory:** 3,000 requests at once over HTTP/2, each filled to the last byte but one: nginx took 963 MB, 66 before.
- **The way out:** from inside the container the two names are open and six other ways are closed, also after a restart of Docker, of the firewall and of the machine. Without the rules five of them stand open. 20 MB sent by the container were counted into the month.
- **One address:** with its share set to 20 MB for the test it got 21 MB and then no page, another address was served, and the owner got one message. Ten judges' whole visits from one address took 4.3 MB; the sign-in page's files for ten empty browsers 11.8 MB.
- **16 requests at once on one connection and not 128:** ten browsers at the same moment, 40 milliseconds away, needed 1.23 seconds with either, and 1.22 over HTTP/1.1. The speed of the line decides there, so this does not show the difference for one judge alone.
- Ten judges at once on an Intel Xeon 6975P-C, 4 cores, not the host: worst first look 15.2 seconds without and 16.1 with the speed limit, worst approval of the plan 5.7 and 5.5.
- **From the partner's side, as the coordinator passed it on:** five points to see before the demo goes online. C11 of the runbook has one line with a check for each.

## Ten judges at once, with #1093 (runs 51809959676, 51813538064, 51815696598 and 51819620783, AMD EPYC 7763)
- The failed load runs above had no #1093, the change that makes ten judges at once possible. With its head 0692f7f51 merged into the try branch only, ten judges ran twelve times through the front door, its limits and its firewall. All ten came to the end each time.
- 4 cores for the server and the judges together: worst first look 13.2, 15.0 and 15.1 seconds from one address, 13.9, 14.3 and 14.0 from ten; worst approval of the plan 4.4, 4.2 and 4.2, then 5.0, 5.6 and 5.3.
- One core for the whole server, the judges on the three others: first look 11.8, 10.7 and 10.3 from one address, 12.5, 13.8 and 12.9 from ten; approval 3.6, 3.5 and 4.0, then 4.5, 4.2 and 4.2. The container held 226 MB at most.
- Run 51813538064 repeated all twelve on two more machines with that processor, now with the `nginx.conf` of the second review. 4 cores: first look 14.3 to 17.4 seconds on one and 11.8 to 13.3 on the other, approval 4.4 to 5.9 and 3.5 to 5.0. One core: 12.0 to 13.8 and 9.6 to 11.9, approval 2.9 to 4.7 and 3.0 to 4.3. All ten at the end each time; nginx held 19 MB at the end.
- Run 51815696598, two more machines, the same settings. 4 cores: 13.3 to 15.1 and 12.7 to 14.0 seconds, approval 4.4 to 6.4 and 3.4 to 5.2. One core: 11.4 to 12.6 and 10.1 to 12.6, approval 3.2 to 4.6 and 3.3 to 4.5.
- Run 51819620783, two more machines, with the server files after the partner's review. 4 cores: 15.2 to 16.4 and 13.0 to 16.0 seconds, approval 4.6 to 6.0 and 3.6 to 5.7. One core: 11.5 to 14.4 and 11.5 to 13.9, approval 3.5 to 4.9 and 2.8 to 4.7.
- So 84 runs on seven machines, and none failed. 14 of the 42 with 4 cores took longer than the 15 seconds that C4 wants; none with one core did, the slowest with 0.6 seconds to spare.
- Without #1093 on the same processor (run 51806186598): 31.2 and 31.5 seconds, 13.8 and 14.0, nobody at the end.
- Five more jobs landed on other processors (an Intel Xeon 6973P-C, a 6975P-C twice, an 8573C, an AMD EPYC 9V74) and ended at once; they do not count.
- `t2d-standard-1` has a core of the same generation and clock. It looks fast enough, with little room; C4 on the real server decides.

## The second review (at f697c7b7a: PASS, five Low) and what came of it
- **Forged addresses.** Only a finished connection puts an address onto the list of shares (`ct status assured`), and the total of 4,000 connections in the kernel is gone, because forged requests would have filled it. nginx bounds the total now: one worker with 8,000 places, for visitors and the service together. When they run out it ends the silent ones. What is left, somebody who forges a judge's own address, stands in part D of the runbook.
- **The line that shuts an address out** asks for the address, so that it stays out of the list of past commands.
- **`install.sh`** starts the front door anew each time, so that an earlier run that ended in the middle leaves nothing behind.
- **`demo-watch`** asks the service first, so a message that cannot be sent no longer keeps old words.
- **"Stop now"** goes without a question for a password, names the box **Authorize**, and C7 lets everybody who may need it send it once.

## The partner's side read the Google commands (#1087, eight points)
- Part E could have deleted in another project. `end.sh` deletes now: it stops without a project's name or in a project without the demo's helper, shows what is there, wants the project's ID typed, and names the project in every call. Tried against stand-ins for Google's answers; it has not run at Google.
- Taken as proposed: the harmless first ssh after B4, two more services in B2, the upgrade before the faster machine, the right two times in C9, the roles that can sign in to the server. Compute Editor holds that right too.
- Read differently: an owner of the project can make a budget for this one project (Google's page on budgets, read 2026-12-25). Both ways stand in P3.
- Open: whether the account has an organisation (P4). The partner's side tells us.
- 16 lines were broken on a copy. One change went unnoticed, the check for an empty project name; its test is there now and finds it.

## The partner's review (at f697c7b7a: no Blocker, no High, three Medium, ten Low; RULES 42 PASS) and what came of it
- **M1, connections that nobody finishes.** They fill no total any more, and the kernel forgets them early. The try asks for connections from forged addresses and in the name of a judge's address; with the settings as they were both tests fail. What is left stands in the last part of the runbook.
- **M2, one address and the month.** One address gets 400 MB in 24 hours in the place of 2,000. The partner proposed 200. Against that: each page of the records reads all of the company's records again, so ten judges in one office can need more on a very busy day; the try measured such a day, 294 MB. The runbook says what a judge sees when the month is used up, and what it costs to open again.
- **M3, the watch.** A step that goes wrong keeps no later one from being done. The site closes before anything is written, so a full disk does not keep it open. A message that does not get out is tried again each minute. When the watch goes wrong or hangs, `demo-watch-failed.service` tells the owner, once an hour at most. With a full disk each minute would have been a new month; the month now stands in memory too.
- **L1** the runbook asks everybody on the server, AI tools too, for `docker inspect --format`. **L2** "Stop now" switches the start at night off when somebody was in the program. **L3** see `install.sh` above. **L4** "New version" brings in new rules of the firewall. **L5** the firewall waits for the network and tries again. **L6** the front door may ask Google's name server over TCP too; the try prints which name server it used. **L7** C6 looks for an IPv6 address. **L8** "busy" and "closed" of the front door come in both languages, with two protecting headers. The page for a request that is too large stays nginx's own: no page of ours sends one. **L9** see the second review. **L10** the runbook says that the try does not start by itself.
- **The runbook:** the price as agreed on #950, A2 after P2 without holding up part B, the demo branch as a start in the place of `main` (Eldon, #950), the roles of somebody who runs the server without being Owner, and curl and the Google Cloud CLI in the licence register.
- **What no test held:** 21 changes of the partner went unnoticed. The unit tests now hold the times and rates of the front door, the redirect to https, each single empty secret, the rights of the files and the disk, the logs, the updates and the order of the firewall.
- Not of this change: the sign-in page does not say that the plain address stands in the server's memory for up to 24 hours (partner, Low). Its text belongs to the screens.

## Four answers by Eldon in chat (2026-12-25, recorded on #950)
- A5: the alarms go to a Slack channel that both founders read. The end day: 10 May 2027, the first day on which the demo is closed. B8: the terms of Let's Encrypt are accepted for `demo.seshna.com`, with hello@seshna.com as the contact. The runbook says all three.
- The partner's side may measure the speed on a second, closed machine for a few hours, with its own steps (#950). It measures 36abdc6e43b8907836f4a3f90eb48b1be9a30142 of #1084, where all 117 proofs of this setup passed.

## The image held to one core, and where the time goes (run 51828563002, on #1084 only)
- Ten judges on an EPYC 7763, the image alone: held to one core the last company opened after 13.0 to 15.0 seconds and the slowest approval took 3.4 to 5.2; free on 4 cores 11.5 to 13.9 and 3.3 to 5.0. A second core hardly helps, because Python works out one thing at a time.
- The partner's old processor was too slow with the same code: 37 to 39 and 29 to 32 seconds (#950). The speed of one core decides, so C4 on the real server stays the answer.
- Each judge costs about 2.7 seconds of the EPYC 7763, one after the other. About half of it repeats work on content that was worked out before. What can be done about it belongs to #1093 and its own security review; nothing of it is in this change.
- A machine at GitHub that was to rehearse a speed test never reported. It is taken out again.

## The one push after both reviews (2026-12-26, another agent, claude-opus-5-6)
- One sentence came into C4 of the runbook: the partner's older processor was too slow with #1093 too (#950). Nothing else of the setup changed.
- `test_host.py`: 85 passed. The docs, hygiene, secret, licence and engine-import checks are OK. The whole try was not run again: since its last run (51823839638, 117 proofs, at 36abdc6e4 of #1084) only the runbook, one line of `test_host.py` and this log differ.

## Tokens or cost
Unknown. No AI call: the try talks to the stand-in.

## Next step
WEB-062: the security review of this part.
