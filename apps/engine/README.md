# apps/engine

Status: draft
Owner: eldon

Purpose: Frappe apps for Part 3 (ERP runtime) and the apply layer of Part 2. Architecture: [engine-adapter](../../docs/architecture/engine-adapter.md), [change-engine](../../docs/architecture/change-engine.md), [spec 03](../../docs/specs/03-erp-runtime.md).

Planned apps
| App | Purpose |
|---|---|
| `core` | Platform glue inside the engine: tenant service identity, event emitter, calendar functions, API for the adapter |
| `compliance` | Country packs and e-invoicing. ZATCA via the **MIT-licensed ERPGulf app** (fork or embed with notice). The AGPL lavaloon app is NOT used |
| `change-engine` | The imported change engine module (renamed; CE-SEC-001..005 fixed on import) |
| `components` | Certified components that need engine code (see [components/](../../components/README.md)) |

Version pin: one consistent Frappe / ERPNext / HRMS version set pinned under ERP-001:
- Frappe Framework: `v15.131.0` in the pinned base image (commit `60bcacf2d515f87b31365c9c236740c1d9d938bb`; the source tree in the image matched it when the image was refreshed, see the [INF-006 log](../../docs/log/2026-12-17-partner-claude-code-inf-006-image-refresh.md); pins in `infra/dev/docker/engine-pins.json`).
- ERPNext: `v15.129.2` (commit `733286eba02fb866efff3165cac9ebc001bb9a90`; the source tree in the image matched it at the same refresh).
- Frappe HRMS: `v15.64.8` (the build checks commit `186900a6e3db4e6f927f1ee20df745bbb082638a`).
- Dev environment: [infra/dev/docker/](../../infra/dev/docker/README.md) (MariaDB 11.4, Redis 7.2.7-alpine BSD-3-Clause).

Licence note: Frappe is MIT; ERPNext and HRMS are GPL-3. SaaS only, never distributed without legal review.

**Empty until gate G1.**
