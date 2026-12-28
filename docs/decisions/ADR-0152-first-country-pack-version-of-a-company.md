# ADR-0152: Where a company's first country pack version comes from (CMP-047)

Status: Proposed
Owner: eldon
Approved by: pending. Eldon's line-by-line read (ADR-0031), the partner's review and the security review (RULES 42) on the PR of this record. Questions A and B: answered yes (Eldon's side on the general word, and for the missed window of A by Eldon's own answers in chat, 2026-12-25 and, for its two limits, [2026-12-28](https://github.com/EldonsLogic/Orrery/pull/1090#issuecomment-8151560762); the partner 2026-12-25). Both answers are built on Eldon's side; the signed list of former accountants (B) is not.

Plan ID: CMP-047.

## Context
- A country pack holds a market's tax rates and rules. Each company is pinned to one version of it. [ADR-0071](ADR-0071-country-pack-store-and-signed-loader.md) and [ADR-0093](ADR-0093-tenant-upgrade-scheduling.md) say how a pin moves from one version to the next: a schedule that the market's accountant approved, canary companies first.
- Nothing says which version a company gets when it has none. ADR-0093 only makes the schedule stop there (`tenant_unpinned`): a person decides, never a guess.
- Taking the newest published version would be a guess. It is signed, but the accountant may not have approved it for companies yet, and the canary companies may not have run it.
- The contract ([country-pack-store.md](../../contracts/country-pack-store.md), assumption 8) also allows a repo pin: a sandbox or test company runs a draft pack that ships with the code. Nothing wrote one yet.

## Decision
1. **A first signed version comes from a schedule that the market's accountant approved.** The caller names the company and the market, never a version (`first_pin` in `services/control-plane/packupgrade/firstpins.py`). The first of these that passes every check of points 2 and 3 gives the version:
   - the market's newest completed schedule that names the company's cohort, while its version is still allowed;
   - the open schedule, only when it waits for exactly this company: it is held with `tenant_unpinned`, the company is on the list of its cohort, and the cohort's window is still open;
   - when neither does, the call is refused with the first reason, or `no_approved_version`. The company has no pin and loads no pack. The same call can pass later, with another schedule.

   So a completed schedule that gives nothing any more never blocks the next one. Examples: its accountant has left, its step-up can no longer be read, or the company's settings do not fit its version.

   A completed schedule also gives nothing when a person stopped the same content later (`content_stopped`): another schedule of the market for exactly that content was rolled back, is being rolled back, or is held by staff. The time of the stop counts, not the age of the schedule that was stopped. So rolling back the older of two schedules stops the newer one too. Only a schedule that was created after the stop, with an approval of its own, gives that content again. Otherwise an approval would go on handing out what a founder or the accountant has just stopped.
2. **The same live checks as for any move.** The version is published, not withdrawn, at or above the floor, and has the content that the accountant approved. While its follow-up is open, only canary companies get it. The pack's bytes are the signed content, and the company's own settings are allowed by it. There is no earlier signed version, so `compatibilityRange` and `migrationRequired` have nothing to say here.
3. **The accountant's approval is the stored one, for exactly this version.** This holds for every signed forward move and every first pin. The schedule now stores the request id of its creation. With it the registry computes again what the accountant's step-up was spent on (market, version, content, publish id, windows, approval reference, request) and compares. The approver must be that market's accountant now, or one who has left since (question B), and not a founder. A forward move also needs a running schedule that names this company and the version it leaves, and the approved window of the company's cohort must be open.
4. **Repo pins are for sandbox and test companies only.** A founder, never a service, names one draft that the code holds, with a review reference (`repo_draft`). It is never chosen automatically. A company with a production row in any market, or on a signed version here, never gets one. A company on a draft is outside the signed rollout. It has two ways off the draft, and only then can it get a production row, in this market or another:
   - a first signed version (point 1);
   - `remove_draft`: a founder takes it off the draft with a written reason, audited. The company's own event stream says so too (`country_pack.pin_changed`, kind `removed`). This is the way out while the market has no approved version yet. The company then has no pack in this market and loads none. The contract allows this only for a sandbox or test row. One founder is enough: the pack rules ask for two people only when the signed index changes (ADR-0071 section 1.8), and one founder may even roll back a production company (Q-655).

   The refusal of a production row can pass later, so it is not marked permanent. It names the market with the draft and what helps there. Whether one company may have rows of different site classes at all is still open (Q-835).
5. **A roll-back never says that a pack is gone while a company is on it.** A first pin has no earlier version, so there is nothing to move back to. When a roll-back has no move left, the registry lists every company of the market that is still on that content, whatever put it there. If there is one, the schedule ends `rollback_blocked`, names it (`leftOnTarget`) and audits it (`tenant_left_on_target`). Such a company gets a corrected version with the next schedule. Going back without a schedule (Q-948, ADR-0093 section 6) leads only to a version that the company has had, so it does not help a company that is still on its first one.
6. **The accountant can stop first pins.** Companies get first pins while a schedule holds itself with `tenant_unpinned`. The market's accountant or a founder may replace that hold with their own; first pins from this schedule, and from an older one with the same content, then stop until a founder releases it.
7. **Refusals that point to a changed record are written down.** A first pin or draft pin refused for pack bytes that are not the signed ones, for an approval that is missing or does not match, or for a draft for a production company, gets one audit entry (`country_pack.pin.refused`).

## Questions A and B
Both are answered yes ([Q-971 and Q-972](../open-questions.md)). The partner: the partner's own words, in chat, 2026-12-25 13:37Z, "Country tax rules: 7. A, 8. A, 9. A" ([PR #1090 comment](https://github.com/EldonsLogic/Orrery/pull/1090#issuecomment-8067704223)); cards 7, 8 and 9 are question A, the missed window and question B. Both are built in `services/control-plane/packupgrade/`, with test doubles for the stores and the signer list. Nothing real is connected. The limits below come from the security review of PR #1008. An answer without them is not this answer.

### A. May first pins count as the canary test for the very first version of a market?
In a new market no canary company has an older version. So nothing is "moved". Without this answer the schedule stops at `canary_untested` (ADR-0093 section 2), and general companies cannot start.

Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner, 2026-12-25: yes.

Limits:
1. Only for the market's first signed version: the market has no completed schedule, and none of its companies was ever on an earlier signed version.
2. Only pins that the registry itself made under this schedule, with this version and content, and that are still the current pin. The proof is read from the pin, not from the schedule record.
3. The 72 hours count from the latest of these pins. The canary window of at least 24 hours stays.

**A missed window.** This was limit 4 in an earlier text. The second security review found that text not safe, so it was asked on its own. When the canary window closes and a move is not recorded in time, the schedule holds `cohort_incomplete` and a founder rolls it back. If every canary company already has the version by then, no company is left that could test it. General companies would get no pack until a next version. If that one needs a migration, or its `compatibilityRange` does not hold the first version, they would never get one.
- The rule: a founder may choose a new canary company that has no pin yet, and a new schedule for the same version starts the window again for it. Its first pin under that schedule is the test. A closed window is never opened again, and pins of an earlier schedule never count.
- Partner, 2026-12-25: yes. Eldon, 2026-12-25, about 17:40Z: Eldon's own answer in chat. Asked "If a tax update misses its test time, may you or Sam restart it with a new test company?", Eldon typed, verbatim: "Yes, restart it" ([PR #1090 comment](https://github.com/EldonsLogic/Orrery/pull/1090#issuecomment-8072498599) and its [correction](https://github.com/EldonsLogic/Orrery/pull/1090#issuecomment-8073828382)). That was the whole question and the whole answer. Two limits were the partner's answer first: the new schedule starts the time from the beginning, and a closed window is never opened again. Eldon was asked about both on 2026-12-28 and answered "Yes, from zero" and "Yes, stays closed" ([PR #1090 comment](https://github.com/EldonsLogic/Orrery/pull/1090#issuecomment-8151560762)). The code does both.

Known weakness: 72 hours in a company without postings test nothing. At least one canary company should be one that will post. No code can prove that today.

**Built (CMP-047):**
- ADR-0093 sections 2.1 and 4 name this one exception.
- `scheduler.py` `_first_pins` finds the pins that pass limits 1 and 2; `_canary_tested` and `_soaked` accept them. The registry's read-only answer `first_pins` gives them from its own pins and their full history, never from the schedule record. When a pin and its history do not fit together, the step is refused (`PU-031`) and nothing goes on.
- `set_row`: only a founder makes a company a canary company. The scheduler service is refused.
- `UpgradeStore.ever_completed` says whether the market ever completed a schedule, also one that was rolled back later. A clear yes or no, or the step is refused.
- Tests: `tests/packupgrade/test_first_version_of_a_market.py`.

Three points where the answer left room. The author of the code chose the stricter reading each time. These three are not a part of the partner's answer of 2026-12-25. They are questions 1 to 3 in the text of PR #1090. Eldon's side, yes to each: taken as recommended under his general typed word of 2026-12-28 ([#950, 8163283819](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8163283819)), not answered one by one. The partner's answer is open. Each founder can still change them in the review of the PR:
- **The 72 hours** start at the later of two times: the pin's `changedAt`, and the moment the registry answered the scheduler about it. So a slow write, or a clock that is behind, never shortens the wait.
- **The pin's time** must lie inside the canary window of its schedule.
- **An urgent first version** goes to canary companies only while its follow-up is open (ADR-0093 section 2). First pins do not count there: that schedule stops at `canary_untested`, as before. If it completed, the market would no longer be new, and its general companies could not get this version any more. A founder rolls it back, and after the follow-up a new schedule with a new canary company goes on.

**Left:** the real store behind `ever_completed` (CMP-054).

### B. Does an approval stay valid after its accountant has left?
As long as the signed list does not name that person, their earlier approval no longer moves a company, forward or first (`approval_invalid`). New companies of that market then wait for a schedule of the new accountant:
- A schedule for a newer version serves them all, each when the schedule reaches its cohort (point 1).
- A schedule for the same version serves new canary companies only. It moves no company, so it stops at `canary_untested` and never reaches the general companies. They wait for the next version, or for the entry in the list. This is the safe side: nobody gets a version that no canary company tested under the new accountant.

Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner, 2026-12-25: yes.

Limits:
1. Only for a person who left. An accountant who was revoked (fraud, a stolen passkey) gives nothing any more.
2. Proven by a dated list of former accountants in the signed trust file, with market, end date and reason. A person who is on neither list passes nothing, so the check in `boundary_refusal` stays and has a second list to look at.
3. The approval was given before the end date. The date is the verified time of the step-up, never `createdAt` of the schedule, which the accountant did not sign.
4. Never a founder, as today.
5. The step-up stays readable for as long as the approval can be used (CMP-054).

**Built (CMP-047):**
- `approval.py` `boundary_refusal` accepts a former accountant within limits 1 to 4, with `StepUpVerifier.verify` for the time.
- `TrustedSigners.former_accountant` (`ports.py`) gives the moment from which that person is no longer the market's accountant, and nothing for a revoked one, also when both lists name them. When the list gives only a day, the moment is the start of that day in the market (the author's reading too). An approval at exactly that moment is too late. Both times are read as real dates and compared as times; one that is not a plain, existing date refuses.
- A signer list without this read gives nothing, so every former accountant is still refused.
- Tests: `tests/packupgrade/test_former_accountant.py`.

**Left:**
- `trusted_signers.json` and its loader (partner's lane): the list of former accountants, and a separate deny-list for revoked ones. They go to row CMP-045 (the partner's answer, 2026-12-26, [PR #1090 comment](https://github.com/EldonsLogic/Orrery/pull/1090#issuecomment-8091288496)).
- The step-up that stays readable (limit 5, CMP-054).

## Alternatives rejected
- The newest published version: skips the accountant's approval for companies and the canary order.
- A version named by the caller and checked against the list: a wrong but allowed version would pass.
- A default version per market in the settings: a second place that can disagree with the schedules.
- A repo pin for a production company that waits: unsigned tax rules in real books.

## Consequences
- A new company in a market with a completed schedule gets its version without a new approval. A market without one needs a schedule first.
- The accountant's step-up of a completed schedule must stay readable until a newer schedule of that market has completed (CMP-054).
- A company that got its first pin from a schedule is not in that schedule's list of moves. When the schedule is rolled back, this company stays on the version, and the roll-back ends `rollback_blocked` and names it (point 5).
- A write that is already past its last check can still miss a change of the same moment: a first pin can land while a roll-back ends, and a draft pin while the company joins a rollout or gets a production row. The real stores (CMP-054) must make these checks part of the write. `ports.py` says which, at `put_schedule`, `commit_pin` and `put_row`.
- The check of a company's own settings needs a public function in the partner's loader (CMP-044) and a stored source of those settings. Until both exist, only a fake answers, and the real adapter must refuse.
- The evidence and the review reference of a pack version are fixed at its first sign-off, scheduled or urgent. That holds for the whole version: with other content or another kind of change it keeps the same ones. An urgent change needs a review reference and a scheduled one has none, so after the first sign-off a change of kind takes a new version too. The second sign-off and the publication find the same ones in the store or refuse, and all three steps write them into the audit trail. To correct a reference after the first sign-off takes a new version. The real store (CMP-054) writes them once and never changes or deletes them, also not after a withdrawal. What the founders answered on 2026-12-28 is that a correction of the evidence after the first signature needs a new version ([Eldon](https://github.com/EldonsLogic/Orrery/pull/1090#issuecomment-8151560762), [the partner](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8151770593)). The founders were asked about the evidence only, and Eldon was told of the two gaps that the code had then. Open for both founders: that the review reference is fixed too, and that both hold for the whole version, so that changed content keeps the same ones and a change between scheduled and urgent takes a new version. The code does all of this now.

- A first signed version after a draft is written as `initial`, with the draft as the version it came from (`fromVersion`), and takes the next pin number. It is the company's first signed version, not an upgrade, because a draft was never signed.
- A service may create a company's first registry row, with the site class that its caller names; it may not change the class later, and it pins no draft. The review reference of a draft and the reason of `remove_draft` are checked for their form only: whether they exist is checked with the real stores (CMP-054).
- A company whose own settings do not fit the older pack cannot go back. Both founders chose option A of [Q-980](../open-questions.md) on 2026-12-26: this company stays on the version that was taken back, ends `rollback_blocked` and is named; the others go back, and the market can get a corrected pack at once. Its settings are not changed. It works with the taken-back rules until a next schedule moves it forward, so a person must help it quickly. The alert to both founders is part of CMP-054.

## Supersedes
none. It adds to ADR-0071 section 3, ADR-0093 and ADR-0094.
