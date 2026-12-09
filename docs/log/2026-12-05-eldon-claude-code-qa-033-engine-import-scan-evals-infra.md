# Session log: qa-033-engine-import-scan-evals-infra

Date: 2026-12-05
Author: eldon
Tool and model: claude-code (Opus 5.5)
Plan IDs: QA-033

## Summary
The QA-022 engine-import check now scans Python under `evals/` and `infra/` too (Q-736, Eldon: yes). `scripts/` and `web/` stay out. Four existing engine-bench files under `infra/dev/docker/` are listed in a documented per-file, per-kind `EXEMPT` table, and an exemption that is no longer needed fails as stale. Stacked on #523 (QA-032).

## Files touched
- `scripts/tests/test_check_no_engine_imports.py`: tests written first (7 new or widened): evals/ and infra/ planted forbidden and dynamic hits fail, clean files pass, web/ and scripts/ still unscanned, evals/ or infra/ alone fails closed, exemption scope per file and kind, stale exemption fails, every real exemption exists outside the product trees with a reason.
- `scripts/check_no_engine_imports.py`: `PRODUCT` (services, connectors: the missing-tree rule), `SCANNED` adds evals and infra, `EXEMPT` with reasons, stale-exemption check, docstring scope decision updated.
- `docs/PLAN.md`: QA-033 set to doing.

## Existing hits found by the wider scan (reported, exempted with reasons, not fixed here)
- `infra/dev/docker/isolation/raw_engine_wsgi.py:22,45`: `import frappe`. This is the SEC-004 throwaway-bench WSGI entry that runs inside the engine process (docker-compose.isolation.yml only), so ADR-0080 point 3 does not bind it. Allowed kind: frappe only.
- `infra/dev/docker/tests/test_erp_014_accounting_properties.py:15`: `spec_from_file_location` on a fixed repo path (the engine app's own suite). Allowed kind: dynamic.
- `infra/dev/docker/tests/test_erp_031_real_bench_valuation.py:201`: `importlib.import_module` of the engine app's own `change_engine.tests` classes. Allowed kind: dynamic.
- `infra/dev/docker/tests/test_inf_015_redis_hardening.py:39,270`: `spec_from_file_location` on a repo file, and `exec` of a repo-constant probe. Allowed kind: dynamic.
These files were outside this task's allowed paths. Markers could not cover them anyway: `exec` is never markable, and the ERP-031 import is an intended engine-module import.

## Checks
- `python3 -m unittest scripts.tests.test_check_no_engine_imports`: 48 tests OK (6 failed before the change).
- `python3 scripts/check_no_engine_imports.py`: OK.

## Decisions
- The missing-tree rule keeps needing `services/` or `connectors/` (row text "still needs only one of the trees"). A root with only `evals/` or `infra/` fails closed.
- Exemptions are per file and per hit kind, live in the checker (not in the exempted files), and fail when stale.

## Tokens or cost
Unknown.

## Next step
Tier 3: Opus or different-model security review and Eldon's line-by-line review of the PR. Possible follow-up: move the three infra test loaders to `repo-owned-loader` markers where they qualify (needs a row; the `exec` in INF-015 and the ERP-031 engine import cannot use markers). `check_no_engine_imports.py` is now about 510 lines, above the ~500 guideline.

## Review fixes (round 1: Sonnet 5.5 and Fable 5.2 comments, Tier 3)
- Exemptions pin the exact hit count per kind (`{"frappe": 2}`, `{"dynamic": 1}` ...): a further hit fails, fewer hits is stale (Sonnet Medium 1 and 2).
- A missing exempt file is a stale exemption whenever evals/ or infra/ exists under the root (Fable Medium 2).
- Any scanned file that imports an EXEMPT file by module path (`import`, `from x import y`, `from x.y import z`) is reported, so the wsgi file is not a re-export point (Fable Medium 1).
- Symlinks in scanned trees are refused (Fable Low); wsgi reason text now says every form of the name is allowed there (Fable Low).
- Tests first: 4 new tests (second hit, missing file, product import of exempt file, symlink); `run_tree` fills valid exempt files so each test shows one effect. 52 tests OK.
- Not changed: file size is now about 565 lines (guideline 500); a split into a helper module needs its own plan row. Relative imports from product code into infra are not resolved (they cannot reach it across top-level trees).

## Round 2: Eldon's line-by-line changes (fix-525b)
Items 4, 6, 7, 8, 9, 10, 11, 14, 15, 16 applied (item 4 reworded after the code; items 19 and 6's infra edit became rows QA-035 and QA-034, since the infra test files are outside this PR).
- Exemptions pin each hit by identity (kind, name, API or statement, source text), no counts and no dedupe; same-line stacking, swapped target or API all fail.
- Symlinked files and directories of any suffix, a symlinked tree root and unreadable files or directories fail closed.
- The exempt-file import guard matches relative imports (resolved against the file path), bare stems by dotted suffix, literal import_module, __import__, run_module, exec or eval of an import and star imports of the parent package; sys.modules stays a known gap.
- Tests first: the new vectors fail on the old checker (11 failures), pass now (60 tests).
- Advisor (Opus) pass: fixed a fromlist route to an exempt file, line-splitting that let a pin match other code, a FIFO that would hang the walk, and deep nesting that crashed with a traceback. Older QA-032 gaps it found (no-op guard function, repo-owned-loader accepting any path, class-body or global rebinds of a constant, match-capture binds, a module returned by `__import__("importlib")`) are not part of #525 and are listed in the PR reply for a QA-032 follow-up row.

## Round 3: Eldon's line-by-line at 08616ede (pipe-525)
- Merged the updated #523 base (six checker conflicts, both sides kept: exec/eval always dynamic, MARKER_SITES, `rel` threaded into `hits_in`, absolute vendored paths under all SCANNED trees).
- Independent review fixes, tests first (3 new tests, each failed before): the pin text is decoded with the file's coding cookie (a utf-7 cookie let a pin match another call); match-case captures are never constant; a star import makes every module-level name dynamic.
- Docs: EXEMPT comment says dynamic pins bind call text, not data; gap list adds a validated-loader spec naming an EXEMPT module, an already-loaded EXEMPT module reached by attribute, and globals() rebinding; QA-034 adds MARKER_SITES entries and drops the empty ERP-014 entry; QA-036 widened.
