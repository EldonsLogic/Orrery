# ADR-0152: Where a company's first country pack version comes from (CMP-047)

Status: Proposed
Owner: eldon
Approved by: pending. Eldon's line-by-line read (ADR-0031), the partner's review and the security review (RULES 42) on the PR of this record. Questions A and B: Eldon's side yes (general word); partner: pending.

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
2. **The same live checks as for any move.** The version is published, not withdrawn, at or above the floor, and has the content that the accountant approved. While its follow-up is open, only canary companies get it. The pack's bytes are the signed content, and the company's own settings are allowed by it. There is no earlier signed version, so `compatibilityRange` and `migrationRequired` have nothing to say here.
3. **The accountant's approval is the stored one, for exactly this version.** This holds for every signed forward move and every first pin. The schedule now stores the request id of its creation. With it the registry computes again what the accountant's step-up was spent on (market, version, content, publish id, windows, approval reference, request) and compares. The approver must be that market's accountant now, and not a founder. A forward move also needs a running schedule that names this company and the version it leaves.
4. **Repo pins are for sandbox and test companies only.** A caller names one draft that the code holds, with a review reference (`repo_draft`). It is never chosen automatically. A company with a production row in any market, or on a signed version here, never gets one. A company on a draft is outside the signed rollout. It leaves the draft through point 1, and only then can it get a production row, in this market or another. Whether one company may have rows of different site classes at all is still open (Q-835).
5. **A roll-back never says that a pack is gone while a company is on it.** A first pin has no earlier version, so there is nothing to move back to. When a roll-back has no move left, the registry lists every company of the market that is still on that content, whatever put it there. If there is one, the schedule ends `rollback_blocked`, names it (`leftOnTarget`) and audits it (`tenant_left_on_target`). Such a company gets a corrected version with the next schedule; the way back is the build of Q-948.
6. **The accountant can stop first pins.** Companies get first pins while a schedule holds itself with `tenant_unpinned`. The market's accountant or a founder may replace that hold with their own; first pins from this schedule then stop until a founder releases it.
7. **Refusals that point to a changed record are written down.** A first pin or draft pin refused for pack bytes that are not the signed ones, for an approval that is missing or does not match, or for a draft for a production company, gets one audit entry (`country_pack.pin.refused`).

## Questions A and B
Both need the partner's yes too, so this record stays Proposed. The code refuses both cases until that yes is on record, with its link ([Q-971 and Q-972](../open-questions.md)). The limits below come from the security review of PR #1008. An answer without them is not this answer.

### A. May first pins count as the canary test for the very first version of a market?
In a new market no canary company has an older version. So nothing is "moved", the schedule stops at `canary_untested` (ADR-0093 section 2), and general companies cannot start.

Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.

Limits:
1. Only for the market's first signed version: the market has no completed schedule, and none of its companies was ever on an earlier signed version.
2. Only pins that the registry itself made under this schedule, with this version and content, and that are still the current pin. The proof is read from the pin, not from the schedule record.
3. The 72 hours count from the latest of these pins. The canary window of at least 24 hours stays.
4. **A missed window.** A closed window is never opened again, and pins made under an earlier schedule never count for a new one. When the canary window closes and a canary company still has no pin, the schedule holds `cohort_incomplete`. A founder rolls it back; it ends `rollback_blocked` and names the companies that already have the version. Then there are two ways on. A new schedule for the same version counts as tested when at least one canary company gets its first pin under it. When every canary company already has the version, the market goes on with the next version: the canary companies move to it like in any upgrade, and that move is the test.

Known weakness: 72 hours in a company without postings test nothing. At least one canary company should be one that will post. No code can prove that today.

**On the day of the partner's yes:**
- ADR-0093 sections 2.1 and 4: the tested-canary rule gets this one exception, with the four limits.
- `scheduler.py` `_canary_tested` and `_soaked`: accept a pin that passes limits 1 and 2, and start the 72 hours at its `changedAt`. The registry gets a read-only answer that gives these pins from its own records.
- `UpgradeStore`: a way to ask whether the market ever completed a schedule (CMP-054).
- Tests: each limit alone keeps general closed, and the missed window runs both ways on.
- `test_the_very_first_version_of_a_market_still_waits_for_the_founders` changes with it.

### B. Does an approval stay valid after its accountant has left?
Today their earlier approval no longer moves a company, forward or first (`approval_invalid`). New companies of that market wait for a schedule of the new accountant, and that schedule serves them (point 1).

Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.

Limits:
1. Only for a person who left. An accountant who was revoked (fraud, a stolen passkey) gives nothing any more.
2. Proven by a dated list of former accountants in the signed trust file, with market, end date and reason. A person who is on neither list passes nothing, so the check in `boundary_refusal` stays and gets a second list to look at.
3. The approval was given before the end date. The date is the verified time of the step-up, never `createdAt` of the schedule, which the accountant did not sign.
4. Never a founder, as today.
5. The step-up stays readable for as long as the approval can be used (CMP-054).

**On the day of the partner's yes:**
- `trusted_signers.json` and its loader (partner's lane): the list of former accountants, and a separate deny-list for revoked ones.
- `TrustedSigners`: a read that gives the end date of a former accountant of a market, and nothing for a revoked one.
- `approval.py` `boundary_refusal`: accept a former accountant within limits 1 to 4, with `StepUpVerifier.verify` for the time.
- Tests: revoked, on neither list, another market, approved after the end date, a founder, and no readable step-up are each refused.

## Alternatives rejected
- The newest published version: skips the accountant's approval for companies and the canary order.
- A version named by the caller and checked against the list: a wrong but allowed version would pass.
- A default version per market in the settings: a second place that can disagree with the schedules.
- A repo pin for a production company that waits: unsigned tax rules in real books.

## Consequences
- A new company in a market with a completed schedule gets its version without a new approval. A market without one needs a schedule first.
- The accountant's step-up of a completed schedule must stay readable until a newer schedule of that market has completed (CMP-054).
- A company that got its first pin from a schedule is not in that schedule's list of moves. When the schedule is rolled back, this company stays on the version, and the roll-back ends `rollback_blocked` and names it (point 5).
- A write that is already past its last check can still miss a change of the same moment: a first pin can land while a roll-back ends, and a draft pin while the company joins a rollout or gets a production row. The real stores (CMP-054) should make these checks part of the write.
- The check of a company's own settings needs a public function in the partner's loader (CMP-044) and a stored source of those settings. Until both exist, only a fake answers, and the real adapter must refuse.

## Supersedes
none. It adds to ADR-0071 section 3, ADR-0093 and ADR-0094.
