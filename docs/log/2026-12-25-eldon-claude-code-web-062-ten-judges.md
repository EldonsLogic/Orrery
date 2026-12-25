# Session log: web-062-ten-judges

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
WEB-062: ten judges at once get through the online demo with room to spare, also on a slower machine.

## Decisions
- First measured where the time went: two heads in one GitHub job, one after the other, twice, on three machines (run 51770254483). Both took the same time on each machine, so the red run of the image job came from a slower machine and showed that the demo needed too much work for one core.

## Files touched
`services/studio/`, `services/blueprint/validator/`, `services/blueprint/compiler/artifact.py`, `services/blueprint/adapter/contract.py`

## Tokens or cost
Unknown. No AI call; the load runs talk to a stand-in.

## Next step
WEB-062: the numbers after the change, and the tests of each cause.
