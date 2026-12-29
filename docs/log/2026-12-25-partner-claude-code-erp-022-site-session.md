# Session log: erp-022-site-session

Date: 2026-12-25
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author model Claude Opus 5.5; committed by the coordinator, Claude Opus 5.6)
Plan IDs: ERP-022

## Summary
Goal (quoted from the brief): "after a failed init or connect, and in a process already bound to a site, no read and no write for customer B can ever run in customer A's database." Done for the adapter's site session on the real engine (every tenant call of the adapter goes through it; the engine's own record hooks run in the site the engine bound), with a fake that follows the pinned engine source; provisioning no longer writes over a state copy (a matching copy on a re-run gets only the ERP-030 rule again: a narrower form of the brief's "refuse", because test_erp_030, not in this lane, runs provisioning twice). Stacked on #1047.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: `_site_session` sends the real engine to a new `_engine_site_session` (refuses a site another caller bound, binds and unbinds its own with `destroy()`, checks the site name and the connected database before the call); the simulator path keeps its behaviour plus a site name check; provisioning refuses a differing state copy and writes its copy insert only; an unreadable copy is `recovery_required` (not retryable).
- `apps/engine/change_engine/change_engine/tests/test_erp_022_site_session.py` (new): engine-like fake, the review's four traces and the decided behaviour.
- `apps/engine/change_engine/change_engine/tests/test_erp_022_site_state_read.py`: no hand resets of the bound site; failed connect moved to the new file; unreadable copy not retryable; provisioning over an existing copy.
- `.github/workflows/tests.yml`: the new test file named on the existing line.
- `docs/decisions/ADR-0157-one-site-per-engine-process-at-a-time.md` and its INDEX row (Proposed).

## Decisions
- [ADR-0157](../decisions/ADR-0157-one-site-per-engine-process-at-a-time.md) (Proposed, both founders asked): one site per engine process at a time; a bound process is refused for other sites, never unbound.

## Tokens or cost
Unknown.

## Next step
ERP-022: #1047 review L3 and L4 (run sheet step 4 and step 1 wording, `=` line; provisioning script advice with `--compose-project`, messages after a part-made site or a failed credentials write); a bench run of the session rules; Eldon's line-by-line and the RULES 42 review of this PR.
