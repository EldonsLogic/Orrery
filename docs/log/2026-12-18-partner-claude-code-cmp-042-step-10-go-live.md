# Session log: cmp-042-step-10-go-live

Date: 2026-12-18
Author: partner
Tool and model: claude-code
Model: Claude Opus 5.5
Plan IDs: CMP-042

## Summary
This session built ADR-0071 item 2 step 10 in `verify_record`. On the verified in-memory bundle it runs `validate_pack` and then the existing go-live gate, in the directory loader's order, and refuses `go_live_refused` with a fixed message. The loader's own messages travel in `.errors`, equal to the directory loader's for the same bytes (CMP39-T25 second half). This is the #817 review M1 item. CMP-042 stays `doing`, because a real ed25519 verifier (T07) is still open.

## What was built
- **`verify_record` takes a required keyword-only `site_class`.**
  - The allowed values are `sandbox`, `test` and `production`: the ADR-0071 item 0 site class, which is the loader's `ENVIRONMENTS`.
  - It is checked with the loader's `_check_environment` before any crypto. There is no default, so leaving it out can never skip the gate.
  - The value is the site class from `PinSource` (step 1, CMP-044). It is never derived from the key environment: ADR-0071 item 0 keeps the two vocabularies separate, and `staging` and `dev` are not site classes.
- **New `check_go_live(pack, bundle, site_class)`**, run after step 9. It follows the directory loader's order:
  1. `validate_pack_or_raise`;
  2. `testOnly`, with the loader's own sentence, label `CC@version`;
  3. `_check_go_live`;
  4. a `RecursionError` gives the loader's "nested too deeply" sentence;
  5. any other exception from the gate refuses with the fixed reason "the go-live gate could not run" (fail closed, never a crash).
- **The refusal is raised outside any `except` block**, so `__cause__` and `__context__` are `None`.
- **`PackStoreRefusal` gains an `errors` keyword**, which passes through to `CountryPackError.errors`.
- **A `testOnly` pack refuses on the store path in every site class (fail closed).** This matches the directory loader without `allow_test_packs` (`docs/compliance/country-pack-framework.md:79`: "Without it a `testOnly` pack is refused in every environment"; ADR-0059 Decision 2 keeps that rule). ADR-0071 step 1 refuses `allow_test_packs` on the store path, and ADR-0071 1.10 serves sandbox and test with repo pins. No accepted ADR conflicts. Whether a sandbox or test store pin may ever load a `testOnly` pack is a founder question (see Next step).
- **`loader._load_schema` is now `@cache`d.** `pack.schema.json` is read once per process, not on every `validate_pack` call. This is deployed code data under ADR-0071 1.9. The cached dict is read-only by convention, and only `validate_pack` uses it.
- **The module docstring now states the exact no-read limit:**
  - Nothing here reads the store, a pack file or a clock.
  - The pack schema and the tz list are read once per process.
  - In a production site class, the existing gate (`certification.py`, read-only here) reads the founders map, the component manifest contract and the registered providers on each call, exactly as the directory loader does.
  - `test_no_pack_file_is_read` proves that no path under the bundle directory is opened.
- **Test fixture.** `BUNDLE` in `test_record_verifier.py` now carries the synthetic sample SA pack (`tests/sample_packs/sa/0.1.0`) under the same identity, with `testOnly: false`. `PACK` stays identity-only.
  - The `verify` helper passes `site_class="test"`.
  - `setUpClass` warms the schema and tz caches, so `test_valid_record_passes_and_reads_no_file` keeps its meaning when run on its own.
  - `test_record_verifier_signoffs.py` needed no change, because it imports `BUNDLE`.

## Files touched
- `components/compliance/country_pack/record_verifier.py`: step 10, the `site_class` keyword, `errors` on `PackStoreRefusal`, docstrings.
- `components/compliance/country_pack/loader.py`: `@cache` on `_load_schema` (1 line).
- `components/compliance/country_pack/tests/test_record_verifier.py`: schema-valid `BUNDLE`, `site_class` in the helper, cache warm-up.
- `components/compliance/country_pack/tests/test_record_verifier_step10.py` (new, 9 tests): certified pass in all site classes; T25 equality with `load_country_pack` (below certified, unverified evidence, empty `reviewedBy`); schema-invalid in all site classes; `testOnly` in all site classes; recursion; any other gate error refuses; `site_class` required and checked before crypto; step 10 only after steps 8 and 9; no pack file read (with a check that the file spy is live).

## Tests and results
- `uv run --no-project --with jsonschema python3 -m unittest discover -s components/compliance/country_pack/tests -t .`: 261 tests OK. The baseline was 252: the 9 new tests were added and the 252 existing ones are unchanged in meaning.
- Each of the three verifier test modules run on its own: OK.
- `discover -s components/compliance/company_calendar/tests` with `hijridate`, because it imports the loader: 158 OK.
- On main, every new test fails. That run is weak evidence, because the unknown keyword raises `TypeError`. The meaningful red is mutation M10 below, where the keyword is accepted but step 10 is missing: 8 failures (before the ninth test was added).

## Mutation checks
Each was run on a scratch copy; the worktree was untouched.

| Mutation | Result |
|---|---|
| M1: `site_class` check removed | 1 test fails |
| M2: `validate_pack` call removed | 2 tests fail |
| M3: inner recursion catch changed | **survived**, so the redundant inner catch was removed; the outer one gives the same sentence |
| M4: `testOnly` check removed | 1 test fails |
| M5: `_check_go_live` removed | 5 tests fail |
| M6: step 10 moved before step 9 | 1 test fails |
| M7: the recursion catch changed | 2 subtests fail |
| M12: the catch-all changed | `test_any_other_gate_error_refuses` errors |
| M8: refusal raised inside the `except` | 7 tests fail |
| M9: `errors` dropped | 7 tests fail |
| M10: step 10 call removed | 8 tests fail |
| M11: `@cache` removed | `test_valid_record_passes_and_reads_no_file` fails |

## Corrections to the pick brief (pick6.md pick 3)
- "Staging and dev pass" should read "sandbox and test pass". Staging and dev are key environments, not site classes.
- The "unparsable `pack.json` refuses at step 10" test is impossible, so it was dropped. Step 8 refuses unparsable JSON as `file_set_invalid`, and a non-object `pack.json` as `record_mismatch`.
- `PackStoreRefusal` had no `errors` field, so one was added.

## Decisions
- No ADR. The step 10 environment reading is settled by ADR-0071 item 0 and step 1: the site class.

## Advisor calls
- 2 calls: one before coding and one before done.

## Next step
- **Founder question:** may a sandbox or test site class load a `testOnly` pack through a store pin? It is built fail closed (refused) for now.
- **CMP-044:** step 1's production site class against a non-production key environment check (`site_class_environment_mismatch`).
- **CMP-043:** the bundle it builds must name the real store version directory. The gate's provider lookup uses `bundle.directory.parents[1]`; a path without that layout now refuses `go_live_refused` ("the go-live gate could not run") instead of crashing.
- **CMP-042:** stays open for ed25519 (T07).
- **Reviews owed:** a different-model security review (RULES 42) and Eldon's ADR-0031 line-by-line review (Tier 3).

## Fix round 1 (review of #841 by Claude Fable 5.2, also the RULES 42 security review)
Builder: Claude Opus 5.5. Owned paths only: `record_verifier.py`, `tests/test_record_verifier_step10.py`, this log.

- **M1 fixed.** `check_go_live` now runs `copy.deepcopy(pack)` after the gate, inside the same `try`, as the directory loader's last check. A schema-valid pack with a free-form `localeDefaults.holidays.announcedDates` entry nested 600 deep now refuses `go_live_refused` with `.errors == ["Country pack SA@0.2.0 is nested too deeply"]`, equal to `load_country_pack`'s, in sandbox, test and production. New test `test_pack_too_deep_to_copy_refuses_as_the_loader_does` uses real nesting (no patch) and asserts `validate_pack` returns no errors first.
- **M2 fixed.** Corrections to the earlier sections of this log, which stay as written:
  - Production reads also include `components/compliance/country_pack/product_choice_paths.json`. "Founders map" means `scripts/lanes.json`. Provider manifests are read only when `requires` is not empty.
  - "Nothing here reads a clock" was wrong. In a production site class the gate reads `datetime.now(timezone.utc)` (`certification.py`) and `date.today()` (`evidence.py`, the host's local date) and ignores `now`. The module docstring now says so. Follow-up, needs its own row: pass `now` into the gate.
- **L3 fixed.** An unknown site class now raises `TypeError("site_class must be sandbox, test or production")`, fixed text, not a `CountryPackError`. `TypeError` was chosen over `ValueError` because `CountryPackError` (and so `PackStoreRefusal`) subclasses `ValueError`, so a caller's `except ValueError` would mix caller bugs with store refusals. `verify_record` no longer imports `_check_environment`.
- **L5 fixed.** The catch-all reason is now "the go-live gate could not run (<class name>)". The test patches `_check_go_live` with `KeyError` and keeps the `Path("x")` case (now `IndexError`).
- **Not changed:** L1 (making `check_go_live` check its own site class) is outside this round's brief; L2 (bounded `.errors`) belongs in the CMP-044 row and tests; L4 (schema cache) touches `loader.py`, not owned here; L6 (open-questions entry) is forbidden by the brief, which leaves `docs/open-questions.md` to the coordinator.
- **Tests:** country_pack suite 262 OK (252 existing + 10 in the step 10 module). Mutations on the worktree file, restored byte-identical (sha256 checked): deep copy removed (3 subtests fail), site class check removed (2 errors), loosened to membership (2 errors), class name dropped (1 fails), catch-all raise moved inside `except` (1 fails).
- **Checks:** see the result file; `check_docs`, `scan_secrets`, `check_repo_hygiene` run after this section was written.
- **Advisor calls:** 2 (one before the approach, one before done).
