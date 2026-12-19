# Session log: cmp-042-ed25519-verifier

Date: 2026-12-19
Author: partner
Tool and model: claude-code
Model: Claude Opus 5.5
Plan IDs: CMP-042

## Summary
This session built the real ed25519 signature check for signed country pack records (ADR-0071 1.5) and the shared test vectors for CMP-038 (CMP39-T07). A forged or altered record now refuses `signature_invalid` under real cryptography, not only under the test double. Nothing is wired into the loader, and no production key exists.

## Files touched
- `components/compliance/country_pack/ed25519_verifier.py` (new): `Ed25519Verifier`, a `SignatureVerifier` over the `cryptography` library.
- `components/compliance/country_pack/tests/test_ed25519_verifier.py` (new): 17 tests.
- `components/compliance/country_pack/tests/vectors/signed_record_vectors.json` (new): the shared vectors.
- `components/compliance/country_pack/record_verifier.py`: the docstring sentence that said the real verifier was not built.
- `docs/legal/licence-register.md`: two rows (sections 1b and 1e) for `cryptography` 51.0.1 (shared path in `scripts/lanes.json`; the register's owner is the partner).

## What was built
- `verify` returns True only when the library accepts the signature under a sound key. A wrong type, a wrong length, an unsound key, a missing or broken library and any library error all return False. `verify_record` turns that into the existing code `signature_invalid`. A signature that is not 64 bytes refuses earlier, at the envelope parse (`record_malformed`, ADR-0071 1.5), and a key that is not 32 bytes at the trust file load (`trust_config_unavailable`, 1.7), so the verifier's own length checks are defence in depth. There is no new refusal code.
- **The key check is ours.** `cryptography` 51.0.1 (OpenSSL 4.1.1) loads small-order and non-canonical public keys. Measured here: under the identity key, one fixed signature (R the identity point, S zero) verified all 64 messages tried. The verifier refuses any key whose y is not below p, and the five small-order y values with either sign bit.
- The library is imported inside `verify`, so the package loads without it and every signature is then refused.
- `BaseException` is caught, except `KeyboardInterrupt` and `SystemExit`, because a panic in the library's Rust code is not an `Exception`.
- **Vectors:** RFC 8032 section 7.1 TEST 1, 2, 3 and SHA(abc) (https://www.rfc-editor.org/rfc/rfc8032.txt, accessed 2026-12-19), without their published secret keys; one signed record with its bundle text (CMP39-T07 needs the digest over a sample bundle); one signed index, checked against its contract schema; and the record signed over the index domain, which must refuse. The signing key was made in memory, and its private half was never written anywhere.

## Tests and results
Python 3.12.3, two scratch environments outside the repo, both with `services/blueprint/requirements.txt`.
- `python3 -m unittest discover -s components/compliance/country_pack/tests -t .` with `cryptography` 51.0.1: 279 run, OK.
- The same without `cryptography`: 279 run, 3 failures and 17 errors, from the 7 tests below (one has 14 subtests). The other 10 new tests and the 262 existing tests pass. Nothing is skipped, so CI without the library goes red:
  - `test_library_is_installed`
  - `test_rfc_8032_vectors_verify_and_any_changed_byte_refuses`
  - `test_small_order_key_refuses_where_the_library_accepts`
  - `test_changed_domain_byte_or_index_domain_refuses`
  - `test_changed_or_small_order_key_refuses`
  - `test_index_vector_verifies`
  - `test_record_vector_verifies`
- `check_docs.py`, `scan_secrets.py`, `check_repo_hygiene.py`: 0 errors.

## Mutation checks
Run in scratch copies; the worktree was not touched. Each change below made at least one new test fail:
- the whole key check removed; only the y below p rule removed; only the small-order set removed; one small-order constant changed; the sign-bit mask removed;
- the type check, the key length check and the signature length check, each removed;
- the library's `verify` call removed; an error returning True; success returning 1 instead of True;
- `except BaseException` narrowed to `Exception`; the re-raise of stop requests removed.

Two of these survived the first run: the sign-bit mask (no vector key had its sign bit set) and the length checks (the library refuses wrong lengths too). RFC 8032 SHA(abc) and a permissive stand-in library now cover them.

There is no guard of ours for S at or above the group order: the library already refuses it, and a test records that.

## Decisions
- None new. The partner accepted the `cryptography` library on 2026-12-16 (decision card for #719). The source is the coordinator's brief and scout note; earlier logs still call this decision open.

## Advisor calls
- Call 1, before writing code: confirmed the small-order key check as the core guard, and the licence policy entry the CI line needs.
- Call 2, before done: accepted the two departures from call 1 (catching a library panic, importing inside `verify`), and asked for the index vector's schema check, the exact refusal codes for wrong lengths and the source of the library decision. All done. Two calls in total.

## Limits and open points
- CI needs the library: the install line in `tests.yml` and an entry in `scripts/licence_policy.json`. Both are outside this task's paths and go to the coordinator. Until then the country pack step is red.
- A missing library looks like `signature_invalid`, not a separate code. The wiring rows should check at start-up that the library is present.
- `trust_files.py` still loads a small-order key; the verifier then refuses every signature under it. Refusing it at load is a possible follow-up.
- A key with a small-order part added to a sound point (mixed order) is not refused. Forging under it still needs the private half. Trusted keys come from deployed code.
- The licence of the OpenSSL bundled in the wheel is UNVERIFIED.
- The docstring of `tests/test_record_verifier.py` still says the repo has no ed25519 library. That file was outside this task's paths.

## Tokens or cost
Unknown.

## Next step
CMP-042 closes once this is merged and the remaining test IDs are checked against the row. Then CMP-043 (index and chain), which can use the index vector.

## Coordinator note (coordinator 191, Claude Opus 5.5)
Added the two edits the builder listed: the `cryptography==51.0.1` install in the CMP-021 step of `.github/workflows/tests.yml`, and its entry in `scripts/licence_policy.json`.

## Fix round 1 of 2 (Claude Opus 5.5, 2026-12-19)
Review of head `a497d7fdd` by Claude Sonnet 5.5: APPROVE, 1 Medium and 4 Low. Each was checked and is real. This section replaces what the sections above say on the same points.

- **L1, fixed.** `load_publish_trust` refuses a small-order or non-canonical publish key as a bad key entry, whatever its status, with the existing code `trust_config_unavailable`. It uses the verifier's own `_sound_key`, so there is one list. One such entry refuses the whole file, like every other bad entry. The shipped production file holds no key, so nothing changes today.
  - New test `test_unsound_publish_key_refuses`: 8 encodings under each of the 3 statuses, plus an all-zero placeholder as the only production key.
  - `test_changed_or_small_order_key_refuses` loaded the identity key through the trust file, which now refuses. It asserts that refusal, then gives the key to the verifier past the loader, so the verifier's own check is still proven.
  - Both tests fail in a scratch copy without the guard.
- **L2, proposed only.** A missing library still looks like a forged record. Sentence for the CMP-043 plan row: "at start-up the store path checks that the ed25519 library works (one shared vector verifies and the same vector with one byte changed does not) and refuses to start if it does not, so a missing library is never reported as a forged record". `docs/PLAN.md` was not edited.
- **L3, fixed.** The docstring of `tests/test_record_verifier.py` no longer says that the repo has no ed25519 library.
- **L4, fixed.** The partner's acceptance of `cryptography` is PR #719 comment 7775316333 (2026-12-16, item 4, card 1), read in this session. The licence register cites it.
- **M1, fixed, after the partner's decision.** `cryptography` was installed only by name in the country pack test step, so its dependency `cffi` (2.1.1, MIT-0) and its known vulnerabilities were outside the licence and audit scans. The first brief said to state this and add no exception. Coordinator 194 then replaced that instruction: the partner answered "2. A" on 2026-12-19 (13:17Z, in coordinator 193's thread, read there in this session) to the card "Licence of a helper library", whose option A was "allow MIT-0 for this helper".
  - `scripts/licence_policy.json`: one exception, package `cffi`, licence MIT-0, with its row in section 1d of the register. MIT-0 is not on the general allow-list. `pycparser` (BSD-3-Clause) needs nothing: its own metadata passes.
  - `components/compliance/country_pack/requirements.txt` (new) holds the one pin, `cryptography==51.0.1`. `tests.yml`, `licences.yml` and `audit.yml` install or audit it, and a change to it starts all three.
  - Still needed before the library ships: the licences of the OpenSSL and Rust crates bundled in the wheel are UNVERIFIED.

Files: `trust_files.py`, `tests/test_record_verifier.py`, `tests/test_ed25519_verifier.py`, `docs/legal/licence-register.md`, `scripts/licence_policy.json`, `components/compliance/country_pack/requirements.txt` (new), `.github/workflows/tests.yml`, `licences.yml`, `audit.yml`, this log.

Tests (Python 3.12.3, scratch environments outside the repo):
- country pack suite with `cryptography` 51.0.1: 280 run, OK (279 before the change, OK);
- the same without it: 280 run, 3 failures and 17 errors, from the same 7 tests as above, none skipped;
- licence scan in a fresh environment built with the `licences.yml` install line (27 distributions): `check_licence_inventory.py`, the same with `--resolved`, and `check_licences.py` all OK;
- controls in a scratch copy: without the `cffi` exception, `--resolved` refuses `cffi==2.1.1 (MIT-0)`; with it, another package under MIT-0 is still refused (exit 1 both times);
- `pip-audit` 2.9.0 on the new file: no known vulnerabilities;
- `scripts/tests/test_check_licence_inventory.py` and `test_check_licences.py`: 50 passed.

Still open: a key whose y is on no curve point still loads, because that check is the library's; every signature under it is refused.

Advisor calls in this round: 2 (before editing; before done).

## Fix round 2 (Claude Opus 5.5, 2026-12-19)
Review of head `84689bb3` for Eldon by Claude Sonnet 5.5: APPROVE, 1 Medium and 2 Low. This section replaces what the sections above say on the same points.

- **Medium, fixed.** `signed_record_vectors.json` has a new `jcs` section with three vectors: input, exact canonical bytes (hex) and SHA-256. No new key or signature.
  - The sort data published in RFC 8785 section 3.2.3. An emoji key and a Hebrew key come out in a different order under UTF-16 than under code point order.
  - A sign-off entry with an Arabic accountant name and nested keys out of order. The name ends in a letter and a separate combining mark, so Unicode normalisation would change the bytes.
  - String escapes, literals, and the integers 0 and 2^53-1.
  - **Where the expected bytes come from:** written out by hand from RFC 8785 sections 3.2.2.2 and 3.2.3 (https://www.rfc-editor.org/rfc/rfc8785, accessed 2026-12-19). A separate ECMAScript script outside the repo and the Python package `rfc8785` 0.1.4 (scratch environment only) gave the same bytes. Our canoniser was run only afterwards, and it matched.
  - New file `tests/test_jcs_vectors.py`, 3 tests: our canoniser gives the bytes and digests; two wrong canonisers fail; an envelope with any other bytes refuses `record_malformed`.
- **Low 1, fixed.** Section 1b of the licence register now gives the licences of the bundled Rust crates and of OpenSSL, read from the Linux wheel. All 48 Linux wheels of 51.0.1 were compared: 40 have the same component list, and the 8 musllinux ones add `libgcc`. Still UNVERIFIED: the Rust standard library, `libgcc`, and the notices to pass on. Lawyer to confirm.
- **Low 2, not here.** The start-up check is in the CMP-043 plan row since PR #859 (merged).

Found, not changed: `services/control-plane/packpublish/canon.py` (CMP-038) sorts keys by code point and fails the first vector. It also accepts negative integers and integers above 2^53-1, which ADR-0071 1.2 does not allow. The record and index keys are fixed ASCII, so key order has no effect on them today.

ADR-0071 1.2 asks the shared vectors (T07, T42) for a non-ASCII string and a key-order case, and T07 for a content digest and signatures. All are now in the file. The malformed digests of T42 are inputs in `test_record_verifier.py`, not shared vectors.

Files: `tests/vectors/signed_record_vectors.json`, `tests/test_jcs_vectors.py` (new), `docs/legal/licence-register.md`, this log.

Tests (Python 3.12.3, `cryptography` 51.0.1, scratch environment):
- country pack suite: 283 run, OK (280 before);
- `record_verifier.py` changed in scratch copies: with `\u` escaping, 2 of the 3 new tests fail; with code point order, 2 of 3 fail.

Advisor calls in this round: 2 (before the approach was settled; before done).
