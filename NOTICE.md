# NOTICE: third-party licences and provenance

This repository is proprietary. This file summarizes what we use or plan to use and under what licence. The full register is in [docs/legal/licence-register.md](docs/legal/licence-register.md) (LEG-004). Licence facts below come from the project research ([docs/research/04-open-source.md](docs/research/04-open-source.md)) and the partner's verified bench installation, re-checked against the GitHub licence API on 2026-11-27 ([docs/research/gpl-saas-boundary.md](docs/research/gpl-saas-boundary.md)). For SaaS-only delivery the GPL boundary is answered by that note plus counsel's written answer on ADR-0074 uncertainties 3 to 6 (LEG-006); counsel reviews before anything that conveys a copy (LEG-017).

| Component | Pinned version | Licence | Use | Notes |
|---|---|---|---|---|
| Frappe Framework | 15.131.0 | MIT | Engine framework | Used as the platform base. Full-stack metadata and ORM. |
| ERPNext | 15.129.2 | GPL-3.0 | Engine, run as SaaS | Enterprise modules. Not bundled in this repository. Not distributed to customers. Our services stay separate and talk over API. |
| Change engine module | 0.1.0 | Proprietary / Founder contribution | Engine app | Guarded apply, DDL gate, rollback, audit, runtime policies (`apps/engine/change_engine/`). |
| Frappe HRMS | 15.64.8 | GPL-3.0 | Engine skeleton now; proposed employee master | Not bundled here. Same SaaS-only rule. No HRMS function is used in production until ADR-0074 is accepted by both founders, counsel's narrow check is done and ERP-038 passes; the ERP-038 bench run is the sandbox exception once the first two hold (ADR-0076 item 8, Proposed). Payroll logic stays in our own service (ADR-0080). |
| Frappe Webshop | - | GPL-3.0 (GitHub licence API, accessed 2026-11-27) | NOT used | E-commerce is our own storefront service (ADR-0076 item 24). |
| ERPGulf ZATCA app | Planned | MIT | ZATCA e-invoicing | Planned; evaluated in the G1 spike (CMP-002). |
| psycopg2 (`psycopg2-binary`) | 2.9.x (Frappe pin) | LGPL-3.0-or-later with OpenSSL exception | PostgreSQL driver, Frappe dependency | Unmodified, inside the engine image only, never conveyed. Conveying the image would need the LGPL text and source for it. See the register. |
| asyncpg | 0.32.0 | Apache-2.0 ([LICENSE](https://raw.githubusercontent.com/MagicStack/asyncpg/v0.32.0/LICENSE) and PyPI `license_expression`, accessed 2026-12-19) | PostgreSQL driver of the regional AI budget store (PLT-011, ADR-0138) and of the channel stores (OPR-015, ADR-0151) | Unmodified library, no further dependency on Python 3.11+. |
| PostgreSQL | 17 (CI image 17.12, pinned by digest) | PostgreSQL License ([text](https://www.postgresql.org/about/licence/), accessed 2026-12-19) | Database of the regional AI budget store (PLT-011, ADR-0138) and of the channel stores (OPR-015, ADR-0151) | Run as a server; not bundled or distributed. |
| valkey-py (`valkey`) | 6.2.0 | MIT ([LICENSE](https://github.com/valkey-io/valkey-py/blob/v6.2.0/LICENSE), accessed 2026-12-25) | Client of the shared limit store (SEC-009, ADR-0156) | Unmodified library, not bundled in this repository; installed only where the limit store is used. |
| Valkey | 9.1 (CI image 9.1.5, pinned by digest) | BSD-3-Clause, two licences: Valkey contributors (2024 on) and Redis Ltd. (2006-2020) ([COPYING](https://github.com/valkey-io/valkey/blob/9.1.5/COPYING), accessed 2026-12-25) | Server of the shared limit store | Run as a server; not bundled or distributed. |
| lavaloon ZATCA app | - | AGPL-3.0 | NOT used | Rejected because of the AGPL. |
| Frappe AGPL apps (CRM, Helpdesk, Insights, Gameplan, LMS, Drive, Print Designer, Books, Press) | - | AGPL-3.0 | NOT used | Forbidden because of the AGPL; list, sources and access dates in [licence register section 2](docs/legal/licence-register.md#2-forbidden-components) (ADR-0080). |

## Provenance
- The change engine is a prototype written by the partner. It was adapted into `apps/engine/change_engine/` (see its `PROVENANCE.md`; source repository `sayegh9/EXRP`, commit `f0ce226dd8d050fbc947caf50657e651e01792b8`). Licence and IP assignment are to be confirmed in the founders' agreement (LEG-001). It has no LICENSE file yet (LEG-002).
- Unicode `confusables.txt` (UTS #39, version 18.0.0), vendored in `services/discovery/connectors/confusables/` under the Unicode License V3 (text in `LICENSE-UNICODE.txt` beside it; provenance in `PROVENANCE.md`). Copyright © Unicode, Inc. Used only to detect look-alike names (DSC-020); recorded in [docs/legal/licence-register.md](docs/legal/licence-register.md).
- Public suffix list (version 2026-12-23_14-22-00_UTC), vendored unmodified in `connectors/email/email_connector/suffix_list/` under the Mozilla Public License 2.0 (text in `LICENSE-MPL-2.0.txt` beside it; source and commit in `PROVENANCE.md`). Used to tell which domain a company registered (DSC-026); recorded in [docs/legal/licence-register.md](docs/legal/licence-register.md).
- Fonts and icons used in `docs/brand` and `web/app`: licences recorded in [docs/legal/licence-register.md](docs/legal/licence-register.md) (fonts: SIL OFL 1.1 and Bitstream Vera, BRD-011; icons: Lucide ISC and MIT, BRD-012). The two subset WOFF2 files and their OFL texts are bundled at `web/app/public/fonts/` (WEB-028; provenance in `docs/brand/font-provenance.md`). Still open: Arabic shaping is unverified in a browser, the glyph gaps (U+063B to U+063F, Readex Pro U+06F0 to U+06F9, no riyal sign) are accepted but not closed, and the subset build script is not in the repo.

## Reference material (ideas only, nothing copied)
- `multica-ai/andrej-karpathy-skills` (`CLAUDE.md`, read 2026-11-11): coding-agent guidelines. GitHub shows no licence for it, so we copy none of its text; [agents/working-principles.md](agents/working-principles.md) restates the ideas in our own words. Re-check the licence before any future copy.
- A one-page "self-improving agent team" prompt guide supplied by the founder on 2026-11-11 (original source and licence unknown, UNVERIFIED): restated in [agents/team-protocol.md](agents/team-protocol.md) and [agents/roles.md](agents/roles.md).

## Trademarks
"Frappe" and "ERPNext" are third-party trademarks. Do not use them in our product name or ads (LEG-009). "Seshna" is the final name (ADR-0066); trademark clearance pending (LEG-008).
