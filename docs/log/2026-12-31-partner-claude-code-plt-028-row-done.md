# Session log: plt-028-row-done

Date: 2026-12-31
Author: partner
Tool and model: claude-code
Plan IDs: PLT-028,PLT-032,SEC-011,PLT-003,DAT-004,ERP-051

## Summary
PLT-028 (the gateway's local audit storage) is done at the scope both founders fixed; its two unbuilt parts move to PLT-032 and SEC-011 as conditions before the storage is connected.

## Evidence that the row is done
- The last five pull requests of the row are on `main`: #1178, #1180, #1189, #1190 and #1191. The map of every test of spec section 8 is in `docs/log/2026-12-29-partner-claude-code-plt-028-close.md`, corrected in `docs/log/2026-12-30-partner-claude-code-plt-028-close-fix2.md`.
- Closing scope: the partner, 2026-12-28, "6. A" ([PR #950, comment 8151770593](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8151770593)): the package is tested against a stand-in store. Nothing is connected to the gateway.
- The split (RULES 53): the partner, 2026-12-31 09:22Z, "A as recommended for all" ([PR #950, comment 8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)). The answered list names it: refusal counts that survive a crash go to PLT-032, own keys per company to SEC-011, both as conditions before the storage is connected, then PLT-028 closes. Eldon's side had asked that the row say where the two parts belong ([PR #950, comment 8236289493](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8236289493)).

## Files touched
- docs/PLAN.md: PLT-028 `done`; conditions added to PLT-032 and SEC-011; a list of the live companies in PLT-003 (a customer whose own rules are missing after a restore is noticed) and a warning for a wrong, empty disk in DAT-004, both before the first real customer, on the yes of both founders; new row ERP-051 (the next fiscal year on customer sites). The rest of it on the same answer of the partner.
- docs/open-questions.md: the partner's own answers on Q-629, Q-631, Q-911, Q-914 (points A and B), Q-915, Q-917 (point C) and Q-927 (case D).

## Decisions
- None new: this records the partner's answer of 2026-12-31.
- Our own placing, for a founder to change: the two conditions of Q-926 (6) and the three open Lows of the last read of PR #1191 stand in PLT-032, because that row makes the next change of this storage.

## Not in this change
- Spec section 5.3 still needs the sentence that names Eldon's side's yes to the cap on the room in use (comment 8236289493). It goes with the next change of the storage, since this pull request changes documents of the plan only.
- The next fiscal year was read in the code and not tested on a real engine.

## Tokens or cost
Unknown.

## Next step
PLT-032 (forwarding) is the next row of this storage. ERP-051 is not started now.
