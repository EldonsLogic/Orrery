# Session log: web-062-pin-test

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
WEB-062: GitHub builds the online demo's container for each pull request that touches it, and the test of the engine's pinned base image knows this one other image.

Cross-lane: approved by partner (chat, 2026-12-25 09:41Z, posted on PR #950)

The approval is for `infra/dev/docker/tests/test_erp_040_pin_manifest.py` only, on three conditions.

## Done
- `online-demo-image.yml`: builds `services/studio/Dockerfile`, starts it with a stand-in for the AI, sends one, three and ten test judges the whole way, restarts it, and looks for the passcode and a judge's words in its log. No key, no call to a provider, nothing is pushed or deployed.
- `test_erp_040_pin_manifest.py`, the three conditions:
  1. A build line without `-f services/studio/Dockerfile` keeps the engine's rule, whose lines are unchanged, and the list of the two engine workflows stays.
  2. `services/studio/Dockerfile` is the only other Dockerfile, and only `online-demo-image.yml` may build it. Every base image in it carries a sha256 digest, and none is the engine's.
  3. A third image, or a base without a digest, turns the test red.
- The README of the studio says what GitHub shows with this job and what only the host can show.

## Checks
- `test_erp_040_pin_manifest.py`: 9 passed. `test_container.py`: 8 passed.
- Broken once each, all red: an engine build without its argument; another Dockerfile in the demo's job; another Dockerfile in an engine job, with the argument; the demo's exact build line in another workflow; a base without a digest; the engine's image as a base.

## Seen and left
- The test finds a build where the line begins with `docker build` or `docker buildx build`. A build on the same line as `run:`, or by an action, was not found before and is not found now. The approval does not cover a change there.

## Tokens or cost
Unknown. No AI call.

## Next step
WEB-062: `test_online_example.py` follows after #1072, because it reads the longer example story of that part.
