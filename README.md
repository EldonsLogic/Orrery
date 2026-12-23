# Seshna

An AI-native business operating system for owner-led companies in the Middle East. One chat, in Arabic or English, interviews the owner, drafts a Blueprint of the business, assembles an ERP from vetted components, simulates a month before go-live, then runs it. Seshna (seshna.com) is the final product name ([ADR-0066](docs/decisions/ADR-0066-final-name-seshna-and-nuqta-s-mark.md)); counsel's trademark clearance is still open. The repository keeps its old name, `EldonsLogic/Orrery`, until it is renamed under GOV-002.

Status: foundation built, product not yet built. Current gate in [docs/GATES.md](docs/GATES.md); what is built and what is ready to start in [docs/STATUS.md](docs/STATUS.md). Markets: Saudi Arabia, the UAE, Egypt and Qatar, all phase 1 ([ADR-0024](docs/decisions/ADR-0024-four-phase-1-markets.md)). Public repository, read-only for outsiders; all rights reserved (see [LICENSE](LICENSE)); not open source.

## Start
- New here: [docs/ONBOARDING.md](docs/ONBOARDING.md) (setup, lanes, first tasks). Humans and agents: [docs/00-START-HERE.md](docs/00-START-HERE.md), then [AGENTS.md](AGENTS.md) and [docs/RULES.md](docs/RULES.md). Delegating to sub-agents: [agents/delegation-playbook.md](agents/delegation-playbook.md).
- Work list: [docs/PLAN.md](docs/PLAN.md). Decisions: [docs/decisions/INDEX.md](docs/decisions/INDEX.md). Risks: [docs/risks.md](docs/risks.md).
- Contributing: [CONTRIBUTING.md](CONTRIBUTING.md). Security: [SECURITY.md](SECURITY.md). Licences: [NOTICE.md](NOTICE.md).

## Layout
`docs/` documentation and plan, `contracts/` interface schemas, `apps/engine/` Frappe apps, `services/` AI and control-plane services, `web/` marketing site and app, `connectors/`, `components/`, `agents/` role specs, `evals/`, `infra/`, `scripts/` docs tooling.

## Checks
```
python3 scripts/build_status.py
python3 scripts/check_docs.py
python3 scripts/check_repo_hygiene.py
python3 scripts/scan_secrets.py
```
