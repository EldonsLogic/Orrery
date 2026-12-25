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
