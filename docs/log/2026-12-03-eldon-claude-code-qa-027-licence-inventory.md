# Session log: qa-027-licence-inventory

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-027

## Summary
Added scripts/check_licence_inventory.py (ADR-0074 rule 7, rest of QA-027), stacked on QA-031 (PR 435, which it imports). It checks a register row per policy Python package, every `pip install` in Dockerfiles, shell scripts and workflows (policy packages and recorded pins only), and the resolved Python inventory including transitive dependencies (metadata SPDX, else recorded policy licence, else NOASSERTION fails; AGPL fails anywhere). New workflow licences.yml runs on every pull request. Finding: the resolved scan caught typing_extensions (PSF-2.0, via pydantic); added a register 1d exception. Unpinned workflow installs (werkzeug, referencing, pip-audit) were added to the policy and register section 1e. pip-audit's Apache-2.0 is UNVERIFIED (from memory). Making licence-scan a required branch-protection check is a repo setting outside this PR. Plan row left `doing` until merge.

## Files touched
- scripts/check_licence_inventory.py, scripts/tests/test_check_licence_inventory.py: scanner and tests (written first, 17 cases)
- .github/workflows/licences.yml: CI job on every PR
- scripts/licence_policy.json, docs/legal/licence-register.md: new policy entries, section 1e, typing-extensions exception
- docs/PLAN.md: QA-027 doing

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
QA-027 flip to done after merge; mark licence-scan required (repo setting). QA-028 covers engine image apps.
