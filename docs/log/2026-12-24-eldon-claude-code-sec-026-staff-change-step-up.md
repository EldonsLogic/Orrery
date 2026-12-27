# Session log: sec-026-staff-change-step-up

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (Claude Opus 5.6, `claude-opus-5-6`, worker of the coordinator)
Plan IDs: SEC-026

## Summary
The Lows of both reads of #935 are closed, and asking for a staff change, approving one and issuing a Blueprint migration grant each spend a single-use step-up ticket bound to exactly what the person was shown (ADR-0047 F2); the 300 s sign-in window is gone from all three.

## Files touched
- services/control-plane/featureflags/admin.py, store.py: people read again after identity's last answer, every refused stop noted, a short random wait between tries, void requests and full quotas refused before the ticket, denials name flag, tenant and request.
- services/control-plane/identity/service.py: `_spend`, `staff_request_digest`, `staff_change_digest`, `_approvable`; request and approval take `step_up_ticket`.
- services/control-plane/identity/mfa/stepup.py: `ticket_ref` moved here from featureflags.
- services/control-plane/blueprintmigration/stepup.py new; service.py, fakes.py: `issue` takes `step_up_ticket`, the grant holds the time and the ticket reference, the per-sign-in spend is gone.
- Tests: test_flags_sec026_followups.py, test_sec026_stepup_staff_change.py, test_migration_step_up.py new; the shared test worlds mint a ticket unless a test passes its own.
- docs: money-kill-release.md (known limits), control-plane README, ADR-0047 F2 and ADR-0117 items 6 and 7 (both Proposed, so edited in place).

## Decisions
- No founder decision. The request step of a staff change is paid too, not only the approval: both people of a two-person act pay, as for flags, and the window can go from the shared caller check.
- A grant runs for 300 s from the payment (before: from the sign-in); same number, later start, same session only.

## Test runs
- First GitHub run (b0a21efd2): red. 220 of the 226 failures were a test helper whose name hid a method of the service; six were real. One was in the code: an approver who confirmed while another approval was being written was told to send a new request; now that approver waits for it and hears "already applied". Five tests still described the old order (a void request is now refused before the code is spent) or the old sign-in window.

## Review round (Claude Sonnet 5.6 at 48babdb42: PASS, 1 Medium, 2 Low; main merged first)
- Medium, closed: a staff change applied after the person who asked had lost the role, the account or the sessions. The request now holds their session version, the approval asks for all three, and the store asks for account and sessions again inside the write. The role store is outside that transaction: a role taken away between the last question and the write is not covered.
- Low, closed: the migration reads the stored revision again after the payment and issues nothing if it changed.
- Low, closed: the list of what still uses the 300 s window names the pack `sign_off`, and the rollout `hold` as a kept choice.
- Local, on a copy: the new tests were red on the code before this round; each of the 9 new guards taken out once turned a test red, as did the 22 of the first version.

## Re-check (Claude Sonnet 5.6 at 15cf2ffe2: PASS, all three closed; 1 new Low)
- Low, closed: ADR-0047 F2 now says that a staff role taken away between the last question and the write is not seen, and what closes that. Text only, no code changed.

## Tokens or cost
Unknown.

## Next step
The ADR-0118 caller checks, last-Owner guard and two-person tenant suspension: second draft PR, stacked on this one (SEC-026).
