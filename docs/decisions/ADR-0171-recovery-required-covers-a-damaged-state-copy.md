# ADR-0171: `recovery_required` also covers a site whose saved state is damaged

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3, `/contracts`: Eldon's line-by-line review, the partner's review, and a security review by a different model, RULES 42)

## Context
The engine adapter contract knew one cause of `recovery_required`: a change that could not be undone, or an outcome that could not be stored. The partner's #1047 (ERP-022, with ADR-0157 Proposed) needs an answer for a second case: the adapter has to read a company's state from its saved copy, and the copy is damaged. Before #1047 a read that failed counted as "no state", so `provision_site` could take a company in use for a new one and write its defaults over it. A damaged copy was answered as `engine_unavailable`, which invites a retry that reads the same damage again. #1047 returns `recovery_required` at stage `acquire` and asks whether the contract widens this code or adds a new one.

## Decision
1. **The code is widened, no new code.** `recovery_required` means: this site is blocked and a person has to resolve it. That holds for both causes, a retry helps in neither, and no caller has to learn a new code.
2. **The two causes stay apart in the text** (contract 5.6.5). A partial change is an outcome, a plan verdict or the site's state. A damaged copy is an error in the `ok: false` envelope, before an operation record exists. Damaged means that the copy cannot be parsed, or holds something the adapter would not have written: a value of the wrong kind, a value outside the allowed set, or a required part missing. A key it does not know is damage too, and so is an older copy without a part that became required later, unless a written rule says how to read it. Both could lose or invent data if the adapter went on, and blocking is the safe side: neither is read as "no site".
3. **Apply and roll-back stay blocked** until a person has resolved the cause. No automatic repair clears it. For a damaged copy this holds when the adapter's own store has no record of the site, because only then is the copy read. While the store has one, nothing is blocked, and the next write replaces the copy.
4. **The damaged copy of a blocked site is never deleted**, neither by the adapter nor by the person who repairs it, who first saves it outside the database. A site without a copy looks like a new site: that is a known limit (contract 5.6.5), and what to do about it is open (Q-1000).
5. **A copy that could not be reached is not damaged.** That stays `engine_unavailable`, which may be retried.
6. **Contract version 0.4.1.** No schema, wire shape or conformance item changes. A minor version would make every adapter list a new contract version for a change of text (contract 4.3). Whether this is a patch or a minor under rule 1 of `contracts/README.md` is open for both founders (Q-1001).
7. **One order of the checks, for every operation** (contract 5.6.5): the request's operation, size and context; the calling service; the saved copy; `onBehalfOf`; then versions, schema, integrity and the rest. So a request that is also wrong in another way has one answer on a damaged site. A service that is refused gets `permission_denied` and one `permission.denied` event, never `recovery_required`. The rule on who the call is made for (`onBehalfOf`) comes after the read, because for `apply` and `rollback` it needs the site's class, which is part of the state.

## Alternatives rejected
- A new code, for example `state_unreadable`: every caller and the error schema would change, and the caller would do the same thing with it.
- `engine_unavailable`: it may be retried, and a retry reads the same damaged copy again.
- `site_not_ready`: it says "yes, later" to a retry, and is also the answer for a site that is absent.

## Consequences
- The code alone does not tell the two causes apart. The form does: `recovery_required` with `ok: false` is the damaged copy. The run book `docs/runbooks/adapter-recovery-required.md` covers a partial change today; its case for a damaged copy comes with #1047.
- **A damaged copy raises no event**, because no operation record exists. Whoever calls the adapter, or the monitoring that calls `health`, has to tell the team. `health` shows the damage only while the store has no record of the site. An event of its own is already a proposal in section 10 of the contract.
- No conformance item covers the second cause: the shared harness has no way to damage a saved copy. The tests are in the partner's #1047.
- The partner's #1047 has to follow the order of item 7 and the meaning of damaged in item 2 (unknown keys and older copies included). Its code is still to be changed to match, as the partner's review of 2026-12-26 on PR #1100 says.

## Supersedes
none
