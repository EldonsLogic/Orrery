# Module template (BPL-067)

Status: draft
Owner: eldon

Starting point for every new module (ADR-0076 item 19). Copy the four parts in the table below, rename, replace the fixtures. At the destination, rename `component.manifest.json` to `manifest.json`. Nothing here ships to customers.

| Part | Where |
|---|---|
| Blueprint component shape | `component.manifest.json` here; valid against `contracts/component.manifest.schema.json` |
| Screen skeleton on fixtures, EN and AR messages, tokens only | `web/app/src/modules/_template/` |
| Eval stub (Egyptian and Gulf Arabic) | `evals/sets/module_template/` |
| Track exit checklist | [exit-checklist.md](exit-checklist.md) |

Checks: `python3 -m pytest services/blueprint/tests/module_template -q`, `cd web && pnpm vitest run app/src/modules`, `python3 -m evals.harness check`.
