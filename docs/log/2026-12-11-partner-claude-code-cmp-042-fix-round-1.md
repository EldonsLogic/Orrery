# Session log: cmp-042-fix-round-1

Date: 2026-12-11
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (fixer sub-agent of the coordinator); advisor calls: 2 (before the approach, before done)
Plan IDs: CMP-042

## Summary
Fix round 1 of PR #719 (CMP-042 slice 1): Eldon's requested change is fixed (the key and the signature are now checked before the contract schema, so unsigned store bytes never reach it), and the RULES 42 Mediums M1, M2 (key and signature codes) and M4 are fixed; M3 and the sign-off half of M2 are carried to slice 2.

## Files touched
- `components/compliance/country_pack/record_verifier.py`:
  - `verify_record` (line 212): `check_key` and `check_signature` run on the parsed body at line 226, before the schema and `semver_key` try block (lines 227 to 234). The docstring (line 218) says why.
  - `bundle_files` docstring (line 188): it sees only the names in the bundle; extra entries in a store version directory are not yet refused (RULES 42 M3, carried).
- `components/compliance/country_pack/trust_files.py:114`: a deny-list entry must match the `kid` pattern. A mistyped kid, such as one with a trailing space, now refuses `trust_config_unavailable` instead of silently revoking nothing (RULES 42 L2).
- `components/compliance/country_pack/tests/test_record_verifier.py`:
  - T03 (line 147): the `{"v":1}` vector now expects `key_unknown`, a security code.
  - New `test_unsigned_payload_never_reaches_the_schema` (line 149). A spy wraps the real schema validator, with a positive control that the spy is called once on a valid record. These inputs refuse with 0 schema calls:
    - 5000 `evidenceRefs` objects with an all-zero signature: `signature_invalid`;
    - the same list under an unknown kid: `key_unknown`;
    - `keyEnv: "production"` with `totp` sign-offs under the dev trust: `key_wrong_environment` (RULES 42 M2);
    - one sign-off under the revoked key: `key_revoked` (M2);
    - one sign-off with a forged signature: `signature_invalid` (M2).
  - New `test_verifier_error_or_non_true_result_refuses` (line 174, RULES 42 M4): a verifier that raises, and one that returns `1`, both refuse `signature_invalid`.
  - `test_file_set_is_closed` comment (line 197): T06 and T26 are partial.
  - `test_unusable_trust_data_refuses` (line 305): the L2 cases.
- This log. The 2026-12-10 cmp-042 log is left as written (logs are append-only); the corrections to it are below.

## Tests
- Tests first. On the unfixed head 039d5cd0, the T03 assertion, the unsigned-payload test and the L2 case failed as expected. The two M4 tests passed, because the code was already correct there.
- After the fix: `python3 -m unittest components.compliance.country_pack.tests.test_record_verifier` ran 19 tests, OK.
- `python3 -m unittest discover -s components/compliance/country_pack/tests -t .` ran 240 tests (238 before, plus 2 new), OK. Scratch venv with `services/blueprint/requirements.txt` (jsonschema 4.26.0).
- Mutations, each on a scratch copy of the package, run against `test_record_verifier.py`; each is now caught:
  - `valid = True` in the `except` of `check_signature`;
  - `if not valid` in place of `if valid is not True`;
  - removing the `check_signature` call.
  - Before this round, the first two survived (RULES 42 M4). Moving the signature back after the schema fails the unsigned-payload test, which was run on the unfixed head.
- Eldon's probe, re-run in scratch on a token with 6000 small objects in `evidenceRefs` (60,850 payload bytes) and an all-zero signature:
  - head 039d5cd0: 59.2 s, `record_malformed`, 0 verifier calls;
  - after the fix: 0.04 s, `signature_invalid`, 1 verifier call.
- Not run: `components/compliance/company_calendar/tests`. That package imports this one, but this round changes no export or behaviour it uses.

## Checks
- `python3 scripts/check_repo_hygiene.py`: OK (4129 files, untracked included).
- `python3 scripts/check_docs.py`: 0 errors, 1 warning that was already there (a broken link in an older Eldon log).
- `python3 scripts/check_lanes.py --base a80c296a --actor sayegh9`: OK; every changed path is under `components/` (partner lane) or `docs/log/`.

## Dispositions (RULES 42 round 1 and Eldon's review)
- Eldon, "unsigned input can cost about 24 s of CPU before the signature is looked at": fixed, as suggested. No length cap was added.
- M1 (CPU before the signature): fixed by the same reorder.
  - Residual: a record signed by a trusted key (active, or retired for a listed record) can still pay the schema's pair-by-pair `uniqueItems` cost, since the contract has no `maxItems` on `evidenceRefs`. That is now an insider-only cost.
  - Suggested to Eldon: a `maxItems` in the record contract (his lane). This code adds no cap the contract does not have.
- M2 (security codes hidden by the schema):
  - The key and signature codes are fixed (`key_wrong_environment`, `key_revoked`, `signature_invalid` now come before the schema).
  - Carried to slice 2: the `signoff_*` codes for sign-off faults the schema catches on a correctly signed record. Step 9 will hold back `signOffs` schema errors until the signature verifies and then raise the step 9 code (builder card 6, CMP39-T48).
- M3 (extra files in a version directory): carried to slice 2.
  - Reason: the fix needs `read_bundle` (CMP-041's `bundle.py`) to carry the names it did not read, or the CMP-043 store port to pass every name it holds. Neither is in this round's paths, and the port does not exist yet.
  - Correction to the 2026-12-10 log and the PR body: CMP39-T06 and T26 are covered **partly** (bundles whose names are given), not in full.
- M4 (no test for a fail-open verifier): fixed with the new test; see the mutations above.
- L2 (mistyped deny-list entry ignored): fixed.
- Not fixed, carried to slice 2:
  - L1 (other checks without an isolating test);
  - L3 (deny-list through a symlink refuses every load; how the file is delivered is a deployment decision);
  - L4 (`assertion_verifier` only checked against `None`; moot while the production key file is empty, and step 9 will hold the verifier);
  - L5 (steps 7 and 9 not built; `verify_record` must not be wired before them, and CMP-043 depends on CMP-042, which stays `doing`);
  - L6 (pre-release identifiers such as `1.0.0-01`; matters when slice 2 orders predecessors).
- L7: text corrections only.
  - ADR-0068 **is** on main at this base. Its grants are signed over the raw payload bytes with no domain string, which the empty-domain case of CMP39-T04 covers, so T04 holds. The 2026-12-10 log said it was not on main.
  - The PR body repeats the footer line and names decision cards it does not contain. The coordinator's PR body update carries the cards.

## Decisions
- No ADR change.
- Order within ADR-0071 item 2 step 6: the row lists "strict parse; digest formats; `kid` rules of 1.7; signature". The code now runs the strict envelope parse, the `kid` rules, the signature, and then the contract schema (which carries the digest formats).
  - It is the same row with the same codes. Every input refused before is still refused.
  - Only a record with several faults may now get the key or signature code (a security code) instead of `record_malformed`.
  - Changed at Eldon's request (review of PR #719 head 039d5cd0). Recommended: the next ADR-0071 revision states that the contract shape check follows the signature.
- The T12 versus step-table reading of the mismatch codes (builder card 3) is still to be recorded in `docs/open-questions.md`, as AGENTS.md asks. That file is not in this round's paths, so it is left to the coordinator.

## Tokens or cost
Unknown.

## Next step
CMP-042 slice 2 (partner):
- step 7 `predecessor` and `supersedes`;
- step 9 sign-offs, with the `signoff_*` codes for schema faults inside `signOffs`;
- extra names in a version directory (M3);
- L1, L3, L4 and L6;
- the ed25519 verifier and the shared vectors (T07).

Then CMP-043.
