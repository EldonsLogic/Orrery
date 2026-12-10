# ADR-0101: Gap-analysis kinds are a data contract, `contracts/gap-analysis-kinds.json`

Status: Proposed
Owner: eldon
Approved by: pending (Eldon's line-by-line review of PR #588, items 5, 8, 11 and 12; security review recorded in the BPL-075 fix session log)

## Context
BPL-075 gave the gap-report kinds and the statutory (rigid) kinds one definition, first as `services/discovery/gap_analysis/kinds.py`. Its home inside the gap analysis package forced a lazy package import, which returned the module instead of the function in some import orders, and made the blueprint service execute a discovery Python file by path, which #523's engine-import guard flags. The kinds are shared by gap analysis (DSC-006, DSC-020), the quote (DSC-008), owner approval (DSC-009) and the component request pipeline (BPL-016), across two services: a contract.

## Decision
1. `contracts/gap-analysis-kinds.json` (0.1.0, draft) holds `kinds` (report order) and `rigid` (compliance, vat, payroll, wps; RULES 21, 30).
2. Each service reads it as data with `json.loads`: discovery through `services/discovery/gap_kinds.py`, the component request pipeline through its own `_load_gap_kinds`. Both refuse the file at import (also under `-O`) unless both lists are non-empty, hold strings matching `[a-z_]+`, do not repeat, and `rigid` is a subset of `kinds`; a repeated JSON key is refused too. No code is executed from another service.
3. `gap_analysis/__init__.py` imports `analyse` eagerly again; quote and owner approval no longer import the gap analysis package for the kinds.
4. A test scans all production code under `services/discovery` and `services/blueprint/component_request` and fails on any private kind list; it also pins the import-order regression.
5. Changing either list is a contract change: ADR, security review, Tier 3.

## Alternatives rejected
- Keep the by-path loader with a `repo-owned-loader` marker coordinated with #523: still executes another service's code and needs a guard exemption.
- Keep `kinds.py` and move it to an import-free top-level module: still code shared across services through a hard-wired path.
- Keep the lazy import with a test only: does not remove the cause.

## Consequences
A blueprint deployment needs `contracts/` (it already reads `contracts/engine-builtin-entities.json`), not `services/discovery`. Two small readers exist, one per service; the guard test checks both against the file and against malformed inputs. Tests: `services/discovery/gap_analysis/tests/test_kinds_one_source.py`.

## Supersedes
None.
