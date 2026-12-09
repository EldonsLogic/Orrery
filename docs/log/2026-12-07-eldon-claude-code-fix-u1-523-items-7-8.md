# Session log: fix-u1-523-items-7-8

Date: 2026-12-07
Author: eldon
Tool and model: claude-code
Plan IDs: QA-032

## Summary
Closed the partner's two open Mediums from the fix-check at faded136: a copy of a conflicted alias now inherits the conflict (items 7 and 14), and a rebound attribute read by a constant lookup on any object (getattr, `__getattribute__`, `vars(x)[...]`, `x.__dict__[...]`, `.get`) resolves through the attribute-alias table (item 8). Q-795 marked RESOLVED with the partner's answer.

A second-model read found four more forms in the same family; all fixed in the follow-up commit: a name bound to getattr or setattr and to an API is a conflict, the alias pass runs until nothing changes (fails closed past 200 passes), setattr through builtins, `__setattr__`, `object.__setattr__` and aliases binds, and `pop`/`setdefault` namespace reads resolve. Starred unpacking and starred setattr stay on the documented gap list.

## Files touched
- scripts/check_no_engine_imports.py: conflict propagation through `_bind`; `lookup_name` fallback in `api_of`, `module_of`, `touches_conflict`; setattr with a constant name binds like an attribute; non-constant lookup fails closed in a file that holds attribute aliases.
- scripts/tests/test_check_no_engine_imports.py: two tests written first (both failed at faded136), including the reproducer `c.load = importlib.import_module; h = getattr(c, "load"); h("frappe")`.
- docs/open-questions.md: Q-795 RESOLVED.

## Decisions
- None new; follows the existing fail-closed rule for the checker.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of QA-032 (#523); Eldon line-by-line of the delta.
