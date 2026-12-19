# ADR-0133: Local demo owner decisions use the real identity and MFA services with test-only parts

Status: Proposed
Owner: eldon
Approved by: Eldon chose option (b) on Q-897 in chat ("Yes, local only", 2026-12-19); line-by-line review pending (Tier 3)

## Context
WEB-062 shows the interview draft on the owner approval screen in the local demo (`services/studio/apphost.py`). Approve,
Ask for changes and Reject need the owner's step-up (ADR-0047 F2, ADR-0124, Q-544). The only signer, factor store and
secret box that exist are test-only, and the gateway sign-in (Q-224, Q-251) does not exist yet. Q-897 listed three
options; a demo-only fake step-up was ruled out.

## Decision
- Local-only exception: the demo host wires the real `IdentityService` and `MfaService` with the test-only
  `TestOnlyHmacSha256Signer`, the in-memory identity and factor stores and the test `FakeBox`
  (`services/control-plane/tests/identity/mfa_helpers.py`). These parts are imported only by
  `services/studio/demo_identity.py`; no other code path reaches them. Everything is in memory.
- Synthetic owner only, loopback only: the host refuses to start on any address but `127.0.0.1`, re-checks the bound
  socket, and serves a decision only from the app's own origin (a missing or foreign `Origin` is refused) with the demo
  token.
- Enrolment at the host's terminal: only when both stdin and stdout are an interactive terminal (a pipe, log or
  redirect gets no secret) it prints the TOTP secret and otpauth URI there (no QR service, nothing downloaded) and
  reads the first code without echo through the real `confirm_totp_enrolment`. Until enrolment succeeds the host
  serves nothing, chat included; a failed enrolment stops it. Recovery codes are discarded; a lost authenticator, or
  an owner session past its refresh (12 hours idle, 7 days in all), means a restart, and the screen says so.
- A request the flow would refuse on its face (decision, reason, note, confirmations, the digests the owner saw) is
  refused before the code is used, so the owner can correct it with the same code; a note naming the engine is
  refused there too. The flow still repeats every check.
- A test in `services/studio/tests/test_apphost_decide.py` fails if any other non-test module imports the test-only
  signer, the test helpers or `demo_identity`.
- One fresh code per decision. The host mints a single-use ticket with the real `step_up_for` (the real escalating
  attempt key: 5 tries, then a lock; replay refused by the TOTP counter) bound to the session, the action
  `owner_approval.decide`, the Blueprint id and the SHA-256 of the exact decision request.
- Q-505 reconciliation, inside the demo host: the flow's `step_up_available` is a non-consuming read of that same
  ticket's grant in the factor store (a demo subclass adds `peek_step_up`; nothing is removed), and
  `resolve(..., step_up=True)`, called by the flow or by the build machine's owner gate, spends it with the real
  `redeem_step_up`. A ticket a refused request did not spend is burnt before the response. No control-plane or
  discovery code changed.
- The gate is the real BPL-020 `BuildStateMachine` in memory; its later gates have ports that always refuse, so the demo
  stops at `owner_approved`. The draft's creation time is fixed per interview so one set of answers is one version.

## Alternatives rejected
- (a) Wait for the Q-505 host adapters and the gateway sign-in: keeps the demo read-only for longer than needed.
- (c) A demo-only step-up: ruled out; it would show an approval path that proves nothing.
- A QR code page: needs a QR library or service; the URI and secret in the terminal are enough for an authenticator app.

## Consequences
- The owner approval screen can be shown end to end locally with a real authenticator app.
- This is not the production adapter: Q-505 still needs a non-consuming ticket read in `MfaService` or the factor store
  port before the real identity adapter goes live. The test-only parts must never leave the demo host.
- Tests cover the refusals: no step-up, wrong code, the attempt lock, replay, stale digest, foreign and missing origin,
  missing token, and the single-use ticket (`services/studio/tests/test_apphost_decide.py`).

## Supersedes
none
