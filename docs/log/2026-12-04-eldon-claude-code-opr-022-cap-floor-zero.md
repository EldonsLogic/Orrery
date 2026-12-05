# Session log: opr-022-cap-floor-zero

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-022

## Summary
Eldon decided 2026-12-04: `purge_cap_floor` defaults to 0 until a number is approved in writing by both founders (10 is not approved). Default changed in `MemoryConfig`, `docs/architecture/tenant-memory.md` and the OPR-024 row. A floor of 0 is fail-closed: the cap check still applies, so any run purging more than the share (default 50 %) halts, including the only row of a one-row tenant, until `allow_one_purge`. New test covers the default and that case.

## Files touched
- services/operate/memory/service.py, tests/test_memory.py; docs/architecture/tenant-memory.md; docs/PLAN.md

Review round (PR 472): a standing cap halt now retries an undelivered alert on each sweep; `allow_one_purge` is refused (`no_cap_halt`, English and Arabic message) unless a cap halt stands, and the run that uses the override is audited (`memory.purge_override_used`); `AdminClaims.role` is required. Decision: the strict `memory.*` audit sink in `services/operate/runtime/memory.py` stays out of this PR and is built in its own PR after PLT-036 (#468) lands, as OPR-023's dependency already requires.
