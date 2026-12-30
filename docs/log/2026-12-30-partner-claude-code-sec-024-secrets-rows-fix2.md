# Session log: sec-024-secrets-rows-fix2

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author; sub-agent of the coordinator). Two advisor calls.
Plan IDs: SEC-024

## Summary
Fix round 2 of 2 on the SEC-024 secrets rows. It works through review 6553955715 (Eldon's side, read by Claude Sonnet 5.6, a different model from the author): 3 Medium and 6 Low. Each claim was checked against ADR-0087 (sections 1, 2, 3, 4, 8, 9 and the Consequences), ADR-0038 item 16, ADR-0040 item 8 and ADR-0060 first. Text only; nothing is built, and no founder decision is written as made.

## Files touched
- `docs/security/secrets-management.md`:
  - Medium 1: `S10b` and `S39`. The store services that unwrap the key are `assignment-write`, plus `assignment-read` and `assignment-snapshot` (author reading of section 4); the drift check is Not decided. Which tenant keys the store may unwrap is Not decided, and the rows state the worst case still allowed today. They recommend a store-only data key bound to the store's purpose and the tenant. ADR-0038 item 16 stays open until residual risk 4 names these readers and SEC-004 tests them.
  - Medium 2: new rows for the store's administration (break-glass) credential (`S49`) and its migration credential (`S50`). For each: who holds it and where it is kept (Not decided, with a recommendation), rotation, what a leak does, what would notice it, and who may never use it. Section 1 and section 4 of ADR-0087 disagree on migrations, so `S50` keeps the stricter reading. `S06` is unchanged; `SEC2-021` and `SEC2-023` name `S49`.
  - Medium 3: the `S38` scope is Not decided, and one key per country store is recommended. The row states the consequence of one key for every country. `S37` and `S48` get the same recommendation.
  - Lows:
    - New row `S51`: the drift check's own identity.
    - New row `S52`: the store's backup key.
    - `S39`: `assignment-read` unwraps the key.
    - `S42`: the deletion approver. ADR-0087 section 2 (founder identity) and section 3 are quoted, against "staff" in section 3 and ADR-0040 item 8. The founder-only reading is marked as the author's; who may approve is for the founders. "Never a staff entry" now quotes section 2.
    - `S33` names who may never sign it.
    - The note under the table is now worded as a proposal. It leaves out P3, P4 and P5.
  - Own pass for the same kinds of gap:
    - `S44`, `S45`, `S46`: what a taken-over service can do beyond its credential.
    - `S41`: the short held lifetime (section 4, P3).
    - `S51`: the leak clause quotes the residual of ADR-0087 section 6.
    - `S47`: who may never write it.
    - `S42` and `S43`: the scope of the pin set marked as the author's reading.
    - The note lists the holders that still have no row, and points key administration to `SEC2-019` and section 4 of the register.
    - `S22` names the new rows.
- `docs/security/threat-model.md`: T53 names `S31` to `S52`, the break-glass credentials and what is still open. The rating and status are unchanged.
- `docs/security/regional-role-assignment-store-security-review.md`: one sentence in the first residual-risk bullet.

## Decisions
- None made. For the founders:
  - which tenant keys the store may unwrap;
  - who may approve a tenant deletion;
  - the scope of the adapter, apply-receipt and no-hold keys;
  - who holds and releases the store's administration and migration credentials;
  - whether migrations run under break-glass rules;
  - the store's backup key and the signer of the read-key revocation list;
  - every other value marked "Not decided".

## Tokens or cost
Unknown.

## Next step
SEC-024: a founder's line-by-line read (Tier 3). The ADR-0038 item 16 and residual risk 4 entries for the store's shared readers are proposed in ADR-0185 (Proposed). ADR-0185's Decision 4 table should be brought in line with `S39`, `S49` and `S51`.
