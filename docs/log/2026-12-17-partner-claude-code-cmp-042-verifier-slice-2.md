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
  - `check_lineage` (line 263), step 7:
    - `predecessor` must be strictly lower by SemVer precedence.
    - Where the index lists that version in `published` or `withdrawn`, the digest must match. The match is by precedence, so `0.1.0+x` cannot dodge the lookup. Either failure refuses `predecessor_invalid`.
    - A `supersedes` equal to the record's own `publishId` refuses `record_mismatch`.
    - Unusable index lists refuse `index_malformed`.
  - `check_signoffs` (line 296), step 9, in the table order. Every check is written by hand with type guards, so a malformed entry gets a code, never a crash. The codes, in order:
    - `signoff_count`;
    - `signoff_role` (roles, and each entry's field set);
    - `signoff_same_person`;
    - `signoff_signer_unknown` (roster role, founder login, founders map, accountant market and name, the NFKC and casefold founder-name rule, and `publishedBy`);
    - `signoff_certification_mismatch` (the `evidence.json` `certification` accountant and founder, and the `signOffRef` format);
    - `signoff_statement_mismatch`;
    - `signoff_mfa` (fields, method, `assertionRef` format and distinct, `boundTo`, the 0 to 300 s window, `signedAt` at most `publishedAt`, `publishedAt` at most now plus 30 s, impossible dates);
    - `signoff_assertion_invalid`. In production every entry needs `webauthn`, a well-formed `signerSignature` whose `credentialId` is one of that signer's roster credentials, and an `AssertionVerifier` result that is exactly `True` (an exception refuses). Outside production the field is optional and only its shape and credential are checked.
    - The last line is the fallback: any contract error held back from step 6 refuses `signoff_role`.
  - `verify_record` (line 376):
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
- (i) Outside production, a `signerSignature` that is present must be well formed and name one of that signer's roster credentials. That is stricter than the ADR, which leaves it unchecked there. It is never passed to the `AssertionVerifier` outside production (ADR-0071 1.8: "production-only"), while the record contract's `x-validator-rules` say "every signerSignature verifies" and the ADR says the contract wins. That conflict is open; the question goes to Eldon on the PR (#817 review L3), and the code is unchanged until he answers.
- (j) Added in fix round 1: an `index` whose `countryCode` is not the pin's refuses `index_malformed`. ADR-0071 step 5 names no code for it; step 3 checks the index `countryCode` and lists `index_malformed`.

## Open items
- Not built, needs other rows or decisions:
  - **step 10**: `validate_pack` and the existing go-live gate on the in-memory bundle (`go_live_refused`). The CMP-042 row covers steps 6 to 10, and neither CMP-043 nor CMP-044 picks step 10 up, so CMP-042 stays `doing` until it is built here (#817 review M1);
  - the real ed25519 `SignatureVerifier` and the shared vectors (T07), which wait for the dependency decision;
  - the real `AssertionVerifier`: WebAuthn parsing, the challenge rule, origin and flags (CMP-045);
  - the full `supersedes` target check (same `packId`, `version`, `contentDigest` as the replaced record, two fresh sign-offs), which needs the replaced record. The fresh sign-offs are now named in the CMP-043 row with test CMP39-T54 (new; the next ADR-0071 revision must add it to the test list), see Fix round 1 M2.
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
- The CMP-042 row stays `doing`: step 10 is not built (#817 review M1), and the ed25519 dependency decision (T07) is still open. It can close only once step 10 is built and T07 is either built or handed to a named row.

## Fix round 1 (#817 review by Claude Fable 5.2, 2 Medium, 5 Low)
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent); advisor calls: 2.

| Finding | What changed | Test |
|---|---|---|
| M1 step 10 not built | Module docstring and `verify_record` docstring list step 10 as not built; Open items and Next step above say CMP-042 stays `doing` until it is built | none (no code) |
| M2 fresh sign-offs on republish | No code. CMP-043 row in `docs/PLAN.md` now names the check against the replaced record (each `signedAt` after the replaced record's `publishedAt`, no `mfa.assertionRef` of the replaced record reused; the statement does not cover `publishId` or `supersedes`, so binding a sign-off to one republish would need a contract change, Eldon's lane) with test CMP39-T54 (new) | owned by CMP-043 |
| L1 step 5 claimed, only pin equality done | New `check_pin_listed`: index `countryCode` equals the pin's and the lists are usable (`index_malformed`), the pinned entry is in `published` (`pin_digest_mismatch`), its version not in `withdrawn` by SemVer precedence (`version_withdrawn`). Floor stays CMP-043. Test fixtures: the default index carries the pin's `countryCode` | `test_pin_listed_in_index` |
| L2 stale docstring | `bundle_files` docstring points to `check_directory_names` | none |
| L3 dev `signerSignature` not verified | No code; conflict recorded in choice (i); question to Eldon on the PR | none |
| L4 four test gaps | Predecessor of the own version with its own digest; `certification.accountant.market` mismatch; `signerSignature` with a missing key and an extra key; an oversize `authenticatorData` | in `test_predecessor_and_supersedes`, `test_founder_and_certification`, `test_production_needs_each_signers_assertion` |
| L5 chained `signoff_mfa` | A flag is set in `except ValueError`; the refusal is raised after it, so no context is chained | `test_mfa_and_times` asserts `__context__` and `__cause__` are `None` |

- Mutations: each of the 10 mutations (the four L4 ones Fable named, L5 raised inside `except`, and five for L1: the call removed, the country check, the published membership, the withdrawn check, the precedence half of it) makes its test fail, and the test passes on the real code; the file was restored byte for byte after each.
- `python3 -m unittest discover -s components/compliance/country_pack/tests -t .`: 252 tests, OK (Python 3.12, jsonschema 4.26.0, scratch venv).

## Fix round 2 (#817 fix-check by Claude Fable 5.2, one new Medium N1)
- N1: `check_pin_listed` now runs the `withdrawn` check before the `published` check, so a pin to a withdrawn version (absent from `published`, as a valid index has it) refuses `version_withdrawn` (not security), not `pin_digest_mismatch`. A pin in neither list still refuses `pin_digest_mismatch` (security); new assertion in `test_pin_listed_in_index`. The flipped test failed on the old order first. Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent); advisor calls: 1. `python -m unittest discover -s components/compliance/country_pack/tests -t .`: 252 tests, OK; `scripts/check_repo_hygiene.py` OK.
- Fix round 2, tightening (coordinator request): `version_withdrawn` only when a withdrawn entry is the pinned entry (version by precedence or exact, same `contentDigest`, same `publishId` where the entry carries one); a withdrawn version with another digest or `publishId` falls through to `pin_digest_mismatch` (security). New test cases in `test_pin_listed_in_index`, seen failing first. Unused `timedelta` import removed from the test file. 252 tests OK; hygiene OK; ruff F,E9 clean.

## Fix round 3 (Eldon's Option B items 2, 3, 4/14, 15/16 and the withdrawn regression)
Partner allowed one extra small round (2026-12-17 22:33Z). Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent); advisor calls: 2.

| Finding | What changed | Test (seen failing on 07a46e50 or under a mutation) |
|---|---|---|
| Medium (Eldon 20:45Z review; Fable r3 N2, same finding): a published pin whose version is also in `withdrawn` under another digest or `publishId` passed step 5 | `check_pin_listed` refuses `version_withdrawn` when any withdrawn entry has the pinned version (by precedence or exact string), whatever its digest or `publishId`; still checked before `published`. The round-2 test that expected `pin_digest_mismatch` for a withdrawn entry with another digest or `publishId` encoded the fail-open and now expects `version_withdrawn` (not security) | `test_pin_listed_in_index`: same two cases with the pin also in `published`; on 07a46e50 both passed verification |
| Item 2 (L1): a non-null predecessor must be listed | `check_lineage` refuses `predecessor_invalid` unless the index lists the predecessor's version (by precedence) with the same digest in `published` or `withdrawn`; the "listed under another digest" refusal stays. It need not be the highest lower version | `test_predecessor_and_supersedes`: unlisted 0.0.9 now refuses (was the passing case); predecessor listed only in `withdrawn` passes; same precedence under another digest beside the listed one refuses |
| Item 3 (F1): Unicode Cf characters | New `_fold`: drops every Cf character, then NFKC, casefold, strip; used for the accountant name and every founder login and name before the comparison only (the stored name is still compared exactly with the record) | `test_accountant_roster`: `El<U+200B>don`, `<U+2060>partner<U+00AD>`, `sayegh<U+FEFF>9`; each passed verification on 07a46e50 |
| Items 4/14 (F2): equality boundaries | No code change | `test_mfa_and_times`: authTime equal to signedAt, and signedAt equal to publishedAt (authTime 60 s before), both pass |
| Items 15/16 | The tests above for items 2 and 3 | as above |

- Mutations, each in a scratch copy, never in the worktree: the round-2 withdrawn rule, the unlisted-predecessor clause removed, the other-digest clause removed, no Cf filter, only U+200B dropped, `timedelta(0) <=` to `<`, `signed_at >` to `>=`. Each fails at least one test; the real code passes all.
- Look-alike letters (for example Cyrillic for Latin) in the founder-name rule are not handled; Eldon asked for an open question, to be recorded by the coordinator (`docs/open-questions.md` is outside this task's paths).
- `uv run --no-project --with jsonschema python -m unittest discover -s components/compliance/country_pack/tests -t .`: 252 tests, OK. `python3 scripts/check_repo_hygiene.py`: OK.
