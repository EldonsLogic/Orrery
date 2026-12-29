# ADR-0124: Owner approval requires a live step-up proof before a decision is sealed

Status: Proposed
Owner: eldon
Approved by: pending (Q-541 and Q-544 answered 2026-11-26 by Eldon, delegated; this ADR records the port change)

## Context
DSC-009's owner approval flow sealed a decision before any step-up was checked when the machine's gate was called next. A session without a fresh MFA step-up could therefore seal a rejection or a request for changes, which blocks a version, or burn the 5-try cap (Q-541, Q-544). The answers to Q-541 and Q-544 require the host to prove a live step-up through a non-consuming check before any decision is written, and to record the proof in the sealed decision. They also hold the Q-505 host adapters and the owner approval screen (WEB-027, WEB-062) back until this ships. `IdentityService.step_up_available(claims)` (SEC-026, ADR-0047 F2) is a non-consuming check of the time window only (see Consequences).

## Decision
- The owner approval identity port gains a required method, `step_up_available(claims) -> bool`. It is non-consuming, and it answers for the verified claims of the calling session, never for a value from a request.
- `OwnerApproval.decide` calls it after resolving the owner and after its own state checks. It always calls it before consuming a step-up and before sealing anything. Only exactly `True` passes. Any other value, or an error, refuses with OA-003 (detail `step_up`): nothing is sealed, nothing is consumed and no try is counted.
- Every sealed decision carries `stepUp: "available"`. When the log is read back, a decision record without that value is OA-009, so the proof cannot be dropped silently.
- The check is a precondition, not the authority. A decision still needs one consumed step-up: the machine's gate consumes it when called, and otherwise the flow does (Q-520). The check can pass and the consumption then fail (a race, for one). For a forwarded decision, which is already sealed, the outcome is sealed as a refused gate call: it takes no effect, but with the gate's code (BS-003) it counts as a try. For a decision that is not forwarded, the flow's own consumption fails with OA-003 and nothing is sealed.
- (Added 2026-12-26, WEB-062, #1093.) Before a decision is sealed, an Emirates ID in its note is replaced by "…" and a line break becomes a space. Every other number stays as the owner wrote it, because the owner decides once on a version. The option `mask_notes` of `OwnerApproval`, off by default, also takes phone numbers, e-mail addresses, IBANs and numbers of 8 digits or more out of the note. Only the demo host switches it on (ADR-0139).
- No schema version bump. No durable store holds owner approval records yet (the service runs `ephemeral` only), so no older record exists.

## Alternatives rejected
- Accepting the safe-direction denial of service (Q-541 option A): the founders refused it.
- A host-side pre-check outside the flow: it would be enforced, but it cannot put the proof in the sealed decision, and every host would have to repeat it.
- Consuming the step-up before sealing in every case: the machine's gate must consume the step-up itself (Q-520), and one step-up cannot cover two calls.

## Consequences
- Every identity adapter wired to this flow must implement `step_up_available`. An adapter without it refuses every decision, which fails closed.
- The Q-505 identity adapter must map this method to a non-consuming check of the credential that its `resolve(..., step_up=True)` consumes (the ADR-0047 F2 ticket); the next point says why `IdentityService.step_up_available` alone is not that check. Neither adapter exists yet.
- Closing the Q-544 try-burn depends on the identity adapter: `step_up_available` must answer for the same credential the gate consumes. This is a condition on Q-505. `IdentityService.step_up_available` reads the sign-in time window, while consumption needs a single-use ticket (ADR-0047 F2), so a session with the window and no usable ticket passes the check, has its forwarded decision sealed and is refused by the gate with BS-003. Five such tries block that owner on that version (OA-007 `tries`). An adapter that cannot meet the condition requires the flow to stop counting BS-003 refusals as tries, with log growth still bounded.
- With that condition, Q-544's blocker on the flow is closed. The host wiring (Q-505) and a real sign-in and step-up path for any screen are still open.

## Supersedes
none (extends the DSC-009 port contract; ADR-0047 F2 unchanged)
