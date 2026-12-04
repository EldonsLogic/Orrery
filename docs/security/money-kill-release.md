# Money-kill release: a proposer and a different approver (GOV-089)

Status: draft
Owner: eldon
Approved by: pending (Tier 3: different-model security review, then Eldon's line-by-line)

Plan ID: GOV-089. Source rule: [ADR-0076](../decisions/ADR-0076-phase-1-module-scope.md) item 12 (pausing money uses a kill, never a global OFF; releasing a money kill needs two people). Code: `services/control-plane/featureflags/admin.py` (`release_kill`, `propose`, `approve`). Tests: `services/control-plane/tests/featureflags/test_flags_kill.py`.

## 1. Rules
1. Engaging any kill (flag, tenant, platform) stays one step: a verified staff human with MFA, no step-up, no role. Stopping is the safe direction.
2. Releasing these kills needs a proposer and a different approver: the platform-wide kill (unchanged, `release_platform_kill`), a tenant kill (`release_kill_tenant`), and a kill on a `money` flag (`release_kill_flag`). A flag counts as `money` if its definition or its sealed pinned category says so; either is enough.
3. Proposer and approver each: verified staff human, the configured restricted-flag role, their own fresh MFA step-up, spent once. The approver cannot be the proposer. A proposal is single use, expires after 15 minutes, and is void once any kill is engaged or released (bound to the kill epoch), so it cannot outlive the incident.
4. A single operator calling `release_kill` for a tenant or a money-flag kill is refused with `FLG-014`, whatever their role, and the refusal is noted in the denial log (`action: kill.release`). Nothing is released.
5. A kill on a non-money flag is still released by one staff human with a fresh step-up (and the role, for a restricted flag). Proposing a two-person release for it is refused (`FLG-003`).
6. Every release is a sealed audit record with `staff_id` (proposer) and `approved_by` (approver).

## 2. Honest limits
- One role serves both levels. The plan row names "the restricted-flag role" for the flag level and "the approve role" for the tenant level; the code has one configured role (`restricted_role`), so both levels use it. A separate tenant-approve role needs a config change in the host wiring. UNVERIFIED whether the founders want two roles.
- Tenant and money-flag release proposals share the store's general proposal cap (`MAX_PROPOSALS`, `MAX_PER_PROPOSER`); only the platform release has its own bucket. A role holder who fills the cap could delay a release until proposals expire. Fixing that changes `store.py`, outside this row's paths: follow-up.
- Not covered here (rest of the GOV-089 row): the launch drill proving one operator cannot resume charges and that callbacks, refunds and reconciliation keep running during a pause, with evidence pinned to the DSC-023 release evidence. That needs the payment build (DSC-023).
