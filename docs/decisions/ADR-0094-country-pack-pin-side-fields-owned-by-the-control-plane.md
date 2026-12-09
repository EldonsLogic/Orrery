# ADR-0094: Country pack pin-side fields are owned and written by the control plane

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: contract and security review, line by line; the other founder reviews)

## Context
[ADR-0071](ADR-0071-country-pack-store-and-signed-loader.md) has the loader read `{siteClass, pin, minIndexSeq, cohort}` through `PinSource` and never write it. The pin format existed ([country-pack-pin.schema.json](../../contracts/country-pack-pin.schema.json)); the other three values (site class, cohort, `minIndexSeq`) had no format and no owner, so a loader or caller could have supplied them. Contract assumption 13 (PR #362) gave them to plan row CMP-047, in Eldon's lane under the tenant version pin row (Q-677). CMP-038 is done (its remainder moved to WEB-050, CMP-053, CMP-054), so CMP-047 can fix the formats. These fields decide which pack version a tenant's tax and ledger content runs and how old an index may be, so a wrong or forged value is a downgrade or rollback attack path (ADR-0071 T03, T14, T17).

## Decision
1. Two new contract documents, version 0.1.0 each, in [contracts/country-pack-store.md](../../contracts/country-pack-store.md) (now 0.5.0): `country_pack_registry_row` (tenant, country, `siteClass` of `sandbox`, `test` or `production`, `cohort` of `canary` or `general`, the current `pinSeq`, `rowSeq`) and `country_pack_floor` (country, key environment, `minIndexSeq`, `indexDigest`, `floorSeq`). Both carry `changedBy`, `changedAt` and one `auditId`, and refuse unknown keys. The record, index, pin and change record schemas do not change.
2. The control plane writes them; the loader reads them through `PinSource` and writes none. The pin schema refuses `cohort`, `minIndexSeq` and `siteClass`, so they can never ride in on a pin.
3. `minIndexSeq` never goes down, goes up by one `floorSeq` per change, is written only after the index it points to (index-then-registry order), and is never above the newest index the store holds.
4. A repo pin may be current only on a `sandbox` or `test` row; a repo pin on a production row is refused when written and again at load (`unsigned_repo_pack`).
5. `check_upgrade` is called only by the registry's own scheduler or a founder-approved staff action, never by the loader, a tenant or a caller argument. It runs for every store pin change, including rollbacks, with the ADR-0071 item 2 and item 3.2 checks live from the store, and the pin moves only on a pass after the audit write. A CMP-038 schedule ref is required on `initial`, `upgrade` and `republish` moves only; a `founder_rollback` carries `approvedBy`, a fresh `stepUpRef` and a `reasonRef`, and no schedule ref. A repo pin (sandbox and test only) is outside this decision: it uses `repo_draft`, cannot be a `republish`, has no accountant or founder approval and no live store checks (contract assumption 8).
6. Every write of a row, floor or pin has one SEC-008 audit entry (staff subjects on the platform security stream only) and is refused if the audit write fails (fail closed).
7. Reference checks for the cross-record rules sit in `contracts/tests/test_country_pack_contracts.py`; the service that enforces them is CMP-053 (scheduling) and CMP-054 (real ports).

## Alternatives rejected
- Put `cohort` and `minIndexSeq` in the pin: a pin is per change and signed off per change; a floor moves on every withdrawal without a pin change, and ADR-0071 CMP39-T49 already says the cohort is not a pin field.
- Let the loader keep its own floor: that is the trust-on-first-use gap T17 closes.
- One combined registry document: the floor is per country and key environment, the row per tenant; one document would repeat the floor on every tenant row and let the two drift.

## Consequences
- Easier: CMP-053 and CMP-054 build against fixed formats; CMP-044's `PinSource` fake can be checked against the schemas.
- Harder: any later change to these formats is a contract version bump with security review.
- `scripts/check_contracts.py` now pairs the registry row, floor and change record example globs with their schemas.
- Decided (Eldon, chat, 2026-12-04): `PinSource` also returns the floor's `indexDigest`, so the loader refuses `index_equivocation` when the index it verified at `minIndexSeq` has another digest; a missing value refuses `registry_unavailable`. The digest is still verified at write time (assumption 14). This changes the `PinSource` shape of ADR-0071 (Proposed); the wording change in ADR-0071 is proposed in Q-755 and agreed with Sam before it lands. Who may call the scheduler is enforced in CMP-053, not here. UNVERIFIED: how SEC-008 records a service actor (same as ADR-0071).
- Decided (Eldon's line-by-line review of #490, 2026-12-05): the floor compare is mandatory at or above the loader's high-water mark and on every seed (`index_chain_broken` when the floor index is not on the walked chain); a cohort change or a first `canary` row carries `scheduleRef` on the row; a row never changes tenant or country and a production row never leaves production; a new production row may wait for its first pin (`pin_missing`). Q-835 asks whether one tenant may mix site classes.

## Supersedes
none
