# Session log: inf-012-preview-secret-redirect

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: INF-012

## Summary
The agent-buildable part of INF-012 (was QA-037, #490 line-by-line item 18): the preview smoke check no longer forwards the `x-vercel-protection-bypass` secret across a redirect. A test first showed the secret reaching a second origin through urllib's automatic redirect.

## Files touched
- scripts/check_preview_engine_markers.py: urllib opener that refuses all redirects; same-origin (scheme, host, port) redirects followed by hand up to 5; an off-origin redirect, a loop or a missing Location fails the check (exit 1); assets only from the same origin; the secret is sent only over https to a `*.vercel.app` host; plain http only to an exact local host (replaces `startswith("http://localhost")`, which accepted `http://localhost.evil.example`); URLs with userinfo are refused.
- scripts/tests/test_check_preview_engine_markers.py: real-HTTP tests on two local servers (secret not sent to the other origin, off-origin redirect fails, same-origin redirect followed, loop capped) and tests for the secret scope and the localhost prefix trick.

## Delegated tasks
- Security review (Sonnet, different model): no high or medium findings; redirect handling confirmed (urllib raises HTTPError on every 3xx, nothing re-sent). Fixed in this PR: (1) every hop and asset URL must pass a strict host check (no userinfo, `%` escapes or backslashes that urllib and the resolver read differently from urlsplit), else it is never requested; (2) `_fetch_once` re-checks the secret scope itself; (3) a set secret that may not be sent to the URL now exits 1 instead of a green "not checked"; (6) response reads capped at 5 MB. Not changed: (4) any `*.vercel.app` host is accepted, as the row specifies (needs a write-access dispatcher); (5) assets after a same-origin redirect resolve against the first URL (nit, no leak); (7) a cross-origin SSO redirect now exits 1 instead of 2 (fails closed).

## Decisions
- Off-origin redirects fail closed instead of being followed without the header: a preview that redirects elsewhere is not the preview under test.
- A custom-domain URL given to workflow_dispatch gets no secret (exit 2, "not checked"), matching the INF-012 row's preview-suffix rule.

## Tokens or cost
Unknown.

## Next step
INF-012 stays open for the founder-gated dev host. The plan row is still `todo` on `main`; this PR does not edit docs/PLAN.md (outside this task's paths). After merge, check past Preview smoke run logs for an off-host redirect and rotate `VERCEL_AUTOMATION_BYPASS_SECRET` if one shows up (row text).
