# Session log: cmp-042-verifier-slice-2

Date: 2026-12-17
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent of the coordinator); advisor calls: 2 (before the approach, before done)
Plan IDs: CMP-042

## Summary
CMP-042 slice 2 of the signed pack record verifier. It adds ADR-0071 item 2 step 7 (`predecessor` and `supersedes`) and step 9 (sign-off, roster, `evidence.json` certification, statement and MFA checks, and the loader half of the production per-signer assertion). It also refuses extra names in a version directory (RULES 42 M3) and gives contract faults inside `signOffs` their `signoff_*` codes (RULES 42 M2, sign-off half). Everything is still pure functions and is not wired into the loader.

## Files touched
- `components/compliance/country_pack/record_verifier.py`:
  - `semver_key` (line 129): empty pre-release identifiers and numeric ones with a leading zero now raise (RULES 42 L6). Predecessor ordering depends on this.
  - `check_directory_names` (line 225): every name the store holds for the version must be a bundle name, with no duplicates and no non-strings. Otherwise it refuses `file_set_invalid` (M3).
  - `check_lineage` (line 237), step 7:
    - `predecessor` must be strictly lower by SemVer precedence.
    - Where the index lists that version in `published` or `withdrawn`, the digest must match. The match is by precedence, so `0.1.0+x` cannot dodge the lookup. Either failure refuses `predecessor_invalid`.
    - A `supersedes` equal to the record's own `publishId` refuses `record_mismatch`.
    - Unusable index lists refuse `index_malformed`.
  - `check_signoffs` (line 270), step 9, in the table order. Every check is written by hand with type guards, so a malformed entry gets a code, never a crash. The codes, in order:
    - `signoff_count`;
    - `signoff_role` (roles, and each entry's field set);
    - `signoff_same_person`;
    - `signoff_signer_unknown` (roster role, founder login, founders map, accountant market and name, the NFKC and casefold founder-name rule, and `publishedBy`);
    - `signoff_certification_mismatch` (the `evidence.json` `certification` accountant and founder, and the `signOffRef` format);
    - `signoff_statement_mismatch`;
    - `signoff_mfa` (fields, method, `assertionRef` format and distinct, `boundTo`, the 0 to 300 s window, `signedAt` at most `publishedAt`, `publishedAt` at most now plus 30 s, impossible dates);
    - `signoff_assertion_invalid`. In production every entry needs `webauthn`, a well-formed `signerSignature` whose `credentialId` is one of that signer's roster credentials, and an `AssertionVerifier` result that is exactly `True` (an exception refuses). Outside production the field is optional and only its shape and credential are checked.
    - The last line is the fallback: any contract error held back from step 6 refuses `signoff_role`.
  - `verify_record` (line 346):
    - New required inputs: `index`, `directory_names`, `signers`, `founders`, `assertion_verifier` and `now`.
    - A naive `now` raises `TypeError`.
    - Production with no `AssertionVerifier` refuses `store_path_not_live` (RULES 42 L4, in this file).
    - Schema errors are now all walked. Any error outside `signOffs` refuses `record_malformed` as before. Errors under `signOffs` are held back for step 9.
    - Order: steps 5, 6, 7 identity, 7 lineage, 8 (names, files, digest, `pack.json` identity), 9.
- `components/compliance/country_pack/tests/test_record_verifier.py`: fixture update only. Every slice-1 assertion stands.
  - `evidence.json` now carries `certification`.
  - Sign-offs carry the real `statementDigest`.
  - A synthetic signer roster is added.
  - The shared set-up moved into a `VerifierCase` base, so the new file reuses it without running the old tests twice.
  - `test_key_environment_and_unknown_keys` now passes a fake assertion verifier to the production trust. Without one, the new `store_path_not_live` check would answer before `key_unknown`; the asserted code is unchanged.
- `components/compliance/country_pack/tests/test_record_verifier_signoffs.py` (new): 11 tests.

## Tests
- `python3 -m unittest discover -s components/compliance/country_pack/tests -t .` ran 251 tests, OK: the 240 from before plus 11 new. Scratch venv with `services/blueprint/requirements.txt`, Python 3.12.
- Covered, by ID:
  - CMP39-T06 and T26 in full (directory names);
  - T18, T19, T20, T21, T22, T38 (sign-off half; the signer-file half was slice 1), T39, T40;
  - T23 predecessor half;
  - T48 loader half: totp, a missing or wrong-format `signerSignature`, an unknown or another signer's credential, a verifier that returns `False` or `1` or raises, staging and dev accept `totp` with no `signerSignature`, and outside production the assertion verifier is never called (a spy checks it). The challenge and the WebAuthn checks are CMP-045's real `AssertionVerifier`.
- Mutations: 25 single-line mutations of the new checks (each check removed or made always-true), on the owned file, restored after. All 25 are caught. The first run had one survivor: the entry field-set check was shadowed by the fallback. A case where a missing field would otherwise raise `KeyError` now pins it.
- Not run: `components/compliance/company_calendar/tests`. This round changes no export or behaviour that package uses; `verify_record` has no caller outside the tests.

## Checks
- `python3 scripts/check_repo_hygiene.py`: OK (4437 files, untracked included).
- `python3 scripts/check_docs.py`: 0 errors, 1 warning that was already there (a broken link in an older Eldon log).
- `python3 scripts/check_lanes.py --base origin/main --actor sayegh9`: OK.
- The diff is about 470 changed lines (166 in the verifier, about 295 in tests), a little over the 400 guide. Most of it is the test cases the ADR list names.

## Decisions (to confirm in review)
The ADR names no code for these cases, so one was chosen for each and pinned by a test:
- (a) `publishedBy` not one of the signers: `signoff_signer_unknown`.
- (b) A founder login not in the founders map, or not the roster's exact `founderLogin` (case-sensitive): `signoff_signer_unknown`.
- (c) The accountant is a founder's `signerId`, or their roster name after NFKC, casefold and strip is a founder login or name: `signoff_signer_unknown`. The strip goes beyond the ADR, in the refusing direction.
- (d) `signedAt` after `publishedAt`, a future `publishedAt`, or a date that does not exist: `signoff_mfa`, with the T22 and T40 time rules.
- (e) Production `totp` or a missing `signerSignature`: `signoff_assertion_invalid`, as T48 says. The step 9 row lists the method under the mfa checks.
- (f) `supersedes` equal to the record's own `publishId`: `record_mismatch`. Step 7 lists only `record_mismatch` and `predecessor_invalid`.
- (g) A contract fault under `signOffs` that no hand check catches: `signoff_role` (the entry is not the shape of its role).
- (h) A malformed `index` input: `index_malformed`. The caller is meant to have verified the index already.
- (i) Outside production, a `signerSignature` that is present must be well formed and name one of that signer's roster credentials. That is stricter than the ADR, which leaves it unchecked there.

## Open items
- Not built, needs other rows or decisions:
  - the real ed25519 `SignatureVerifier` and the shared vectors (T07), which wait for the dependency decision;
  - the real `AssertionVerifier`: WebAuthn parsing, the challenge rule, origin and flags (CMP-045);
  - the full `supersedes` target check (same `packId`, `version`, `contentDigest` as the replaced record, two fresh sign-offs), which needs the replaced record (CMP-043 store port, `check_upgrade` 3.2).
- Not in this slice's paths, carried:
  - L3 (a deny-list through a symlink) and the `trust_files.py` half of L4 (`load_publish_trust` checks the verifier only against `None`);
- L1 (isolating tests for older checks): in my paths, but carried to keep this PR near the size guide.
- The step 7 rule does not require `predecessor` to be the *highest* lower listed release, or to be non-null when the index lists a lower version. ADR-0071 step 7 and T23 do not ask for it. Recommended: ask Eldon whether the index walk in CMP-043 should check it.
- Contract semver: `semver_key` is stricter than the contract's semver pattern, which accepts `1.0.0-01`, `1.0.0-a..b` and Arabic-Indic digits. One such version anywhere in an index now refuses every record load of that country with `index_malformed`. That fails closed, but widely. Recommended: Eldon tightens the contract pattern to SemVer 2.0 (his lane).
- Credential binding: the assertion verifier gets only the `(credentialId, publicKey)` the assertion names, so CMP-045 cannot accept another credential of the same signer.
- `verify_record` must still not be wired in before CMP-043 passes a verified index, the store's directory listing and the signer roster.

## Tokens or cost
Unknown.

## Next step
- CMP-043, the pack store read path. It will call `verify_record` with the verified index, `directory_names` from the store port, `load_signers()` and the founders map.
- The CMP-042 row can move to `done` once the ed25519 dependency decision is recorded, or with T07 handed on to a later row. That is the coordinator's call.
