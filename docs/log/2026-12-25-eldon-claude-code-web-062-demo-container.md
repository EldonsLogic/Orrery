# Session log: web-062-demo-container

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The container of the online demo and what checks it, cut from the demo branch (part C3 of four): the image, the server's worker, the start check, the proxy check, the stand-in for the AI and the load run.

## Files touched
- services/studio/Dockerfile, Dockerfile.dockerignore, requirements-online.txt (new): the image, every package pinned by version and hash.
- services/studio/worker.py (new): the time limits for a slow visitor.
- services/studio/rehearsal.py (new): the service goes a judge's whole way once by itself before it opens.
- services/studio/load_check.py, stand_in_ai.py, check_proxy.py (new): what the person who sets up the host runs before a judge has the link.
- services/studio/online.py: the rehearsal at the start, and the guard that a real key never goes to the stand-in's address.
- scripts/check_licences.py, scripts/licence_policy.json, docs/legal/licence-register.md: a requirement with hashes is read; the image's packages and base images are recorded.
- services/studio/README.md: settings, steps for the host, load run, proxy.
- .github/workflows/tests.yml: the server package for the worker's tests.

## Decisions
- ADR-0141 (accepted, #943). Nothing goes online with this change.
- The two compiles behind a new practice company are of two different plans: the one that the owner approved, and the copy for the practice system without the kinds of field that it can't hold. So one can't stand for the other, and both stay. The README says what that means for the choice of a host.

## Tokens or cost
Unknown. No AI call; the load run talks to a stand-in.

## Next step
WEB-062: one small piece is left after this one and #1072: the image job on GitHub (`online-demo-image.yml`), which waits for the partner's word on the base image rule, with its line in the README and `test_online_example.py`, which reads the example story of #1072.

## Before the draft pull request
- The load run fails when a judge still has no company after the repeats of a page, also with `--slow-is-fine`; a test shows it, and it goes red when the rule is taken out.
- The reason for the 10 seconds of an approval stands beside the number: ten who press together are heard one after the other, and a page gives up after 20.
- The README says what the host needs for ten judges at once: one instance on a fast core, so that the last of ten has a company in less than 30 seconds.
- `test_load_check.py` asked the stand-in for every fact of the example story. The longer story is part of #1072, so here the test asks only that each fact found stands in the story; the full check comes with `test_online_example.py`.
- From the last read of #1076: a space whose message or approval is at work is not put away when more spaces are open than the service keeps in memory. The rule was there; now a test goes red without it.

## The host's settings, after the check of the plan for the host
- `check_proxy.py` shows on the real host that an address a visitor invents changes nothing: wrong passcodes, each with another invented address, must all be counted as one visitor. A second command from another network shows that two networks count apart. Tried against made-up proxies: one that writes the header, one that adds to it, one that passes a visitor's own on, a balancer behind the visitor, an inside address, an address with a port.
- `load_check.py` asks for the passcode without showing it, or reads it from a file that only its owner can open. In front of the command it stayed in the shell's history.
- README: the AI key has a workspace of its own and lasts a week longer than the event; deleted backups that can be brought back count as backups; at the end no copy of the database is made, and what is deleted has an order.
- From the first review of #1081 (claude-sonnet-5-6, no Blocker or High, three Medium, three Low, RULES 42 PASS), all six fixed:
  - The load run passes only when every judge came to the end, and names the judge and the step otherwise. It passed before when judges ended with a fault it did not know. In the runs that are quoted (GitHub 51724374150, 51748903442, 51751328112, 51758692795) every judge did all 19 steps: 190 requests for ten.
  - It asks the service first which AI it has (`/healthz` says `aiStandIn` while the stand-in is set) and goes on only with the stand-in, or with `--real-ai`. The end of the run says which one answered.
  - The test of the stand-in with the real AI library compares with what the stand-in finds in the story, and GitHub installs that library now, so the test is never skipped there.
  - A sign-out that fails makes the run fail; the test without a proxy no longer depends on the speed of the machine.
- Written without the name of a host or its commands: the server files are a part of their own.
