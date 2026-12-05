# Session log: qa-032-engine-import-guard

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-032,QA-022

## Summary
Hardened the QA-022 engine-import check against the nine demonstrated bypasses plus relative, `.pyi`/`.pyw` and wrong-root gaps (PR #397 review items 41-45, 47, 55); Tier 3, security tooling.

## Files touched
- scripts/check_no_engine_imports.py: alias, star-import, getattr, subscript, exec/eval/compile, runpy, pkgutil, importlib.util loader tracking; relative-import segment check; `.pyi`/`.pyw`; fail on missing trees; full gap list and scope decision in the docstring
- scripts/tests/test_check_no_engine_imports.py: failing-first planted tests for every bypass
- services/blueprint/adapter/harness.py, services/studio/engine.py: shared `refuse_engine_module` guard in both marked loaders, with tests in services/blueprint/tests/adapter/test_engine_guard.py and services/studio/tests/test_studio_security.py
- Marker-only comments (no code change, now the `repo-owned-loader` marker, see Review fixes) on four existing loader or eval lines the stricter check now reports: services/blueprint/tokens/brand_tools.py, services/discovery/interview/catalog.py, services/operate/runtime/untrusted.py, services/blueprint/tests/test_engine_mapping.py. A bare compile() of a non-constant source is not flagged (inert; its exec or eval is), which keeps partner-lane services/gateway/tests untouched. These are outside the brief's path list; Eldon to confirm.
- docs/PLAN.md (QA-032), docs/open-questions.md (Q-736)

## Decisions
- Q-736 resolved yes (Eldon, line-by-line): evals/ and infra/ will be scanned via new row QA-033; SCANNED not widened in this PR.

## Tokens or cost
Unknown.

## Review fixes (independent review comment 7436574300, Eldon's line-by-line accepted)
- Medium 1: `validated-loader` now exempts only importlib.import_module or __import__, and only when the enclosing function calls `refuse_engine_module`; never exec, eval, loaders, runpy or a name outside a call.
- Medium 2: the four repo-owned loaders and the test eval use the new `repo-owned-loader` marker, valid only for spec_from_file_location, spec_from_loader and eval.
- Tests first in scripts/tests/test_check_no_engine_imports.py (guard needed, only import calls, repo-owned scope, real files use the right marker).
- Added row QA-033 (depends QA-032); resolved Q-736.

## Next step
Partner cross-model review; QA-033.

## Line-by-line fixes (Eldon's review at head 6f19f6d0, items 4, 5, 9, 10, 12, 20)
- Three bypasses reproduced and closed, planted tests first: `getattr(<module>, name, default)`, `.get()` on a module namespace dict (`builtins.__dict__`, `vars(builtins)`, `__builtins__`), and a module held on an attribute (`self.il = importlib`, `C.il`).
- Docstring: the new forms listed as caught; two gaps added (compile() code run without exec or eval; the guard is matched by name only).
- Independent review of the Risky items (different model) found more; its options were taken, tests first:
  - item 10: every other reach into an import module fails closed or is resolved (`builtins.getattr`, a getattr alias, `__getattribute__`, `.__getitem__`, a namespace dict bound or passed on, `getattr(importlib, "util")`);
  - item 12: every exec and eval is dynamic unless its constant source has a literal engine import (the inner source was read without the file's aliases);
  - item 13: markers count only at the six files in `MARKER_SITES`;
  - item 21: Q-795 (is the real adapter in-process?).
- Other: lambda parameters, class-body names and global/nonlocal names never evaluate to a constant; only module-level imports shadow eval/exec/compile/__import__; an absolute `services.`/`connectors.` path to a vendored engine copy is flagged; remaining alias and private-path forms, `pydoc.locate` and `importlib.resources` added to the gap list.
- Advisor (different model) NO-GO fixed: any dict method on a module namespace dict other than a called `.get`/`.__getitem__` fails closed; `from builtins import getattr as g` is a getattr alias; type-level `__getattribute__` and `__import__(..., fromlist=[...])` added to the gap list.
