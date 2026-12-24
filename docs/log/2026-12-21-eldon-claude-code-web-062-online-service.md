# Session log: web-062-online-service

Date: 2026-12-21
Author: eldon
Tool and model: claude-code / Opus 5.5
Plan IDs: WEB-062

## Summary
First part of the online judge demo (ADR-0140, Proposed). Unfinished: there is no online host yet and nothing is online.

## Done
- ADR-0140: the design, and its exceptions to Q-896, ADR-0133 and ADR-0139. Eldon approved the plan; the partner has not answered.
- `services/studio/online_store.py`: spaces, saved answers, message and space limits, and a spending ledger that charges the worst case before a call.
- `services/studio/demo_phone.py`: the "Test phone" code over the real step-up checks.
- `apphost.py`: a long first message is read as the story, no longer skipped as a greeting; labels can be replaced. `demo_ai.py`: `provider()` split out of `connect()`.

## Next step
1. `services/studio/online.py`, a WSGI app. One `DiscoveryRuntime` subclass per space with its own tenant id, `TestPhone` and `DemoAI`; save `session.to_dict()` and the draft stamp after each turn, restore with `Session.from_dict`. Wrap the provider transport with `Store.hold` and `settle`; release a hold only on `ProviderNotReached`.
2. In it: passcode sign-in, `__Host-` cookie, Origin and Host checks, one message at a time per space (429), 2,000 character messages, `/v1/demo/{sign-in,phone,restart}`, `/healthz`, the engine-name check on every reply, static pages limited to `/demo/`, `/chat/`, `/blueprint/`, `/approval/` with the headers of `web/app/vercel.json`.
3. Run it with gunicorn (MIT; one worker, threads). Waitress is ZPL-2.1, which the licence list does not allow. Add the licence rows.
4. Screens in a separate PR: same-origin live mode without a token, sign-in page, test phone box, three-item menu, notice, example, start again.
5. Container file, security review, partner's line-by-line review.

## Files touched
See Done, plus `services/studio/tests/test_online_store.py` and the import guard in `test_apphost_decide.py`.

## Decisions
- ADR-0140 (Proposed).

## Tokens or cost
No provider spend.
