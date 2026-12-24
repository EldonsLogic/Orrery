# ADR-0152: Where a company's first country pack version comes from (CMP-047)

Status: Proposed
Owner: eldon
Approved by: pending. Eldon's line-by-line read (ADR-0031), the partner's review and the security review (RULES 42) on the PR of this record.

Plan ID: CMP-047.

## Context
- A country pack holds a market's tax rates and rules. Each company is pinned to one version of it. [ADR-0071](ADR-0071-country-pack-store-and-signed-loader.md) and [ADR-0093](ADR-0093-tenant-upgrade-scheduling.md) say how a pin moves from one version to the next: a schedule that the market's accountant approved, canary companies first.
- Nothing says which version a company gets when it has none. ADR-0093 only makes the schedule stop there (`tenant_unpinned`): a person decides, never a guess.
- Taking the newest published version would be a guess. It is signed, but the accountant may not have approved it for companies yet, and the canary companies may not have run it.
- The contract ([country-pack-store.md](../../contracts/country-pack-store.md), assumption 8) also allows a repo pin: a sandbox or test company runs a draft pack that ships with the code. Nothing wrote one yet.

## Decision
1. **A first signed version comes from a schedule that the market's accountant approved.** The caller names the company and the market, never a version (`first_pin` in `services/control-plane/packupgrade/firstpins.py`). In this order:
   - the market's newest completed schedule that names the company's cohort, while its version is still allowed;
   - otherwise the open schedule, only when it waits for exactly this company: it is held with `tenant_unpinned`, the company is on the list of its cohort, and the cohort's window is still open;
   - otherwise the call is refused (`no_approved_version`). The company has no pin and loads no pack.
2. **The same live checks as for any move.** The version is published, not withdrawn, at or above the floor, and has the content that the accountant approved. While its follow-up is open, only canary companies get it. The pack's bytes are the signed content, and the company's own settings are allowed by it. There is no earlier signed version, so `compatibilityRange` and `migrationRequired` have nothing to say here.
3. **The accountant's approval is the stored one, for exactly this version.** This holds for every signed forward move and every first pin. The schedule now stores the request id of its creation. With it the registry computes again what the accountant's step-up was spent on (market, version, content, publish id, windows, approval reference, request) and compares. The approver must be that market's accountant now, and not a founder. A forward move also needs a running schedule that names this company and the version it leaves.
4. **Repo pins are for sandbox and test companies only.** A caller names one draft that the code holds, with a review reference (`repo_draft`). It is never chosen automatically. A production company, or a company on a signed version, never gets one. A company on a draft is outside the signed rollout. It leaves the draft through point 1, and only then can it become a production company.

## Questions for the founders
The code refuses in both cases until they are answered.
- **A. The very first version of a market.** No canary company has an older version, so nothing is "moved" and the schedule stops at `canary_untested` (ADR-0093 section 2). General companies cannot start. May a first pin that the registry made under this schedule count as the canary test, with the same 72 hours of waiting? Recommendation: yes. The canary companies then run the version for the same time as in any upgrade. It changes ADR-0093 section 2.
- **B. An accountant who has left.** Their earlier approval no longer moves a company, forward or first (`approval_invalid`), so new companies of that market wait for a schedule approved by the new accountant. Should an approval given while they were the market's accountant stay valid? Recommendation: yes, as ADR-0071 item 1.7 already says for versions signed earlier.

## Alternatives rejected
- The newest published version: skips the accountant's approval for companies and the canary order.
- A version named by the caller and checked against the list: a wrong but allowed version would pass.
- A default version per market in the settings: a second place that can disagree with the schedules.
- A repo pin for a production company that waits: unsigned tax rules in real books.

## Consequences
- A new company in a market with a completed schedule gets its version without a new approval. A market without one needs a schedule first.
- The accountant's step-up of a completed schedule must stay readable until a newer schedule of that market has completed (CMP-054).
- A company that got its first pin from a completed schedule is not in that schedule's list of moves. When the schedule is rolled back later, this company stays on the version. The way back for it is part of Q-948.
- The check of a company's own settings needs a public function in the partner's loader (CMP-044) and a stored source of those settings. Until both exist, only a fake answers, and the real adapter must refuse.

## Supersedes
none. It adds to ADR-0071 section 3, ADR-0093 and ADR-0094.
