# Third-party licence register

Status: accepted
Owner: partner

Principle 1: Build on open source; record every licence. Every adopted open-source component, framework, service base image, and engine add-on must be recorded here with its upstream source, version, licence, and architectural boundary.

## 1. Engine and ERP runtime components

| Component | Upstream / source | Pinned version | Licence | Role / Why used | Boundary & compliance notes |
|---|---|---|---|---|---|
| **Frappe Framework** | [github.com/frappe/frappe](https://github.com/frappe/frappe) | 15.131.0 | MIT | Core web framework, DocType metadata, Desk, ORM, MariaDB abstraction, auth, RBAC, REST APIs, background worker jobs. | Permissive; no copyleft restrictions. Modified or configured freely. |
| **ERPNext** | [github.com/frappe/erpnext](https://github.com/frappe/erpnext) | 15.129.2 | GNU GPL v3.0 | Foundational enterprise ERP modules (Accounts, Selling, Buying, Stock, HR, Manufacturing). | SaaS-only runtime behind platform gateway (ADR-0002). Never distributed as client software or binaries. Invisible to end customers (ADR-0016). |
| **Change engine module** | `apps/engine/change_engine/` (adapted from partner prototype) | 0.1.0 | Proprietary / Founder contribution | Deterministic configuration change engine: safety guardrails, DDL plan inspection gate, 6-stage deploy with advisory lock, rollback, and runtime policy engine. | Adapted from partner prototype (commit `f0ce226dd8d050fbc947caf50657e651e01792b8`). IP assignment to be formalized under LEG-001/LEG-002. Runs as an engine app. |
| **Frappe HRMS** | [github.com/frappe/hrms](https://github.com/frappe/hrms) | 15.64.8 | GNU GPL v3.0 | HR skeleton now; proposed employee master (records, documents, leave, attendance, expenses) under ADR-0076 item 8. Payroll calculation stays in our own service (ADR-0080). | SaaS-only runtime behind platform gateway (ADR-0002). Pinned for G1 dev bench under ERP-001. No HRMS function is used in production until ADR-0074 is accepted by both founders, counsel's narrow check is done and ERP-038 passes. Sandbox exception: once the first two hold, the ERP-038 bench run may exercise HRMS functions in its pinned sandbox, which is how the third check can pass (ADR-0076 item 8, Proposed). |
| **ERPGulf ZATCA app** | [github.com/ERPGulf/zatca_erpgulf](https://github.com/ERPGulf/zatca_erpgulf) (accessed 2026-11-14) | v3.0.1 (draft evaluation; tag commit `d906ba7`) | MIT | Saudi ZATCA Phase 2 e-invoicing integration. | Early draft evaluation in CMP-002 ([docs/compliance/zatca-erpgulf-evaluation.md](../compliance/zatca-erpgulf-evaluation.md)). Upstream MIT licence and checked direct/runtime deps confirmed (accessed 2026-11-14); transitive tree UNVERIFIED. PROPOSED wrapper/vendoring without Desk UI (ADR-0016) requires an ADR and, if vendored, a dedicated PR with `PROVENANCE.md`. |
| **psycopg2** (`psycopg2-binary`) | [github.com/psycopg/psycopg2](https://github.com/psycopg/psycopg2) (LICENSE and PyPI metadata read 2026-11-27) | 2.9.x (Frappe v15.131.0 pins `psycopg2-binary~=2.9.1`; PyPI latest 2.9.13) | LGPL-3.0-or-later with a special OpenSSL linking exception (LICENSE file); optional BSD-style licence for a few adapter files. PyPI says "LGPL with exceptions"; GitHub's API reports NOASSERTION. | PostgreSQL driver pulled in by the Frappe Framework as a dependency; not used by our own services. | Unmodified library, imported dynamically, inside the engine image only; the image is never conveyed (ADR-0002), so no LGPL conveying duty arises (INFERENCE, [docs/research/gpl-saas-boundary.md](../research/gpl-saas-boundary.md)). Conveying the image would trigger the LGPL (text, source, relinking) and needs a re-check of the bundled libpq and OpenSSL. Not for use in distributed clients. The scanner reports NOASSERTION, so the build allowlist needs an explicit entry. |

### 1b. Python libraries used by our own services

| Component | Upstream / source | Pinned version | Licence | Role / Why used | Boundary & compliance notes |
|---|---|---|---|---|---|
| **hijridate** | [github.com/dralshehri/hijridate](https://github.com/dralshehri/hijridate) (PyPI `hijridate`, successor of the deprecated `hijri-converter`; accessed 2026-11-18) | 2.6.0 | MIT (package metadata, accessed 2026-11-18) | Umm al-Qura Hijri to Gregorian conversion in the document intake (CMP-022) and the Ramadan periods of per-company working hours (CMP-023, `components/compliance/company_calendar/`). Tables cover 1343 to 1500 AH; outside that it raises: the intake drops the date, and the calendar fails closed with `calendar_range`. | Permissive, pure Python, no network. Table accuracy against the official Saudi calendar is UNVERIFIED beyond the library's own claim; a Saudi accountant should spot-check month starts before dates drive any legal or tax logic. This applies with extra force to the CMP-023 Ramadan hours, which are close to labour law (the spec, section 3, repeats the caveat). The pin must equal the engine package's pin; a CMP-023 test fails when they differ. |
| **cryptography** | [github.com/pyca/cryptography](https://github.com/pyca/cryptography), [PyPI](https://pypi.org/project/cryptography/51.0.1/) (accessed 2026-12-19) | 51.0.1 | Apache-2.0 OR BSD-3-Clause ([LICENSE](https://github.com/pyca/cryptography/blob/51.0.1/LICENSE) and package metadata, accessed 2026-12-19) | Checks the ed25519 signature on signed country pack records (CMP-042, ADR-0071 1.5, `components/compliance/country_pack/ed25519_verifier.py`). Verification only: no key is made, held or used for signing. | Permissive, unmodified, not vendored. Accepted by the partner on 2026-12-16 (decision card for #719, as recorded in the coordinator's brief). Pulls in `cffi` (2.1.1 tested, MIT-0) and `pycparser` (3.12 tested, BSD-3-Clause), both from package metadata read 2026-12-19. The binary wheel bundles OpenSSL (4.1.1 in the tested Linux wheel); its licence and the notices of the bundled Rust crates are UNVERIFIED here. If it is missing, every signature is refused. |
| **IANA time zone database** (tzdb) | [data.iana.org/time-zones/tzdb/LICENSE](https://data.iana.org/time-zones/tzdb/LICENSE) (accessed 2026-12-10) | Not pinned: the operating system's copy, read through Python `zoneinfo` (latest release at IANA: 2026f, [version file](https://data.iana.org/time-zones/tzdb/version), accessed 2026-12-10) | Public domain; the files `date.c`, `newstrftime.3` and `strftime.c`, where present, are BSD-3-Clause (LICENSE file, accessed 2026-12-10) | Time zone names, offsets and daylight-saving transitions: country pack time zone validation (CMP-021) and the company time zone helper (CMP-026, `components/compliance/company_calendar/timezones.py`). | Data only, not vendored or modified. An outdated copy gives wrong local times after a government changes its rule, so images need tz data updates. |
| **tzdata** (pip package, optional runtime data) | PyPI `tzdata` ([metadata](https://pypi.org/pypi/tzdata/json)), [github.com/python/tzdata](https://github.com/python/tzdata) (accessed 2026-12-10) | Not declared in our requirements; latest seen 2026.6 | Apache-2.0 (PyPI metadata and the repository [LICENSE](https://github.com/python/tzdata/blob/master/LICENSE), accessed 2026-12-10) | The IANA data as a Python package. `zoneinfo` looks each name up in the system time zone folders first and falls back to this package for a name the system has no file for, and `available_timezones()` lists the names of both (standard library `zoneinfo/_zoneinfo.py` and `_tzpath.py`, read in Python 3.12.3 on 2026-12-10). So the zone names the country pack rule accepts depend on the host. Measured 2026-12-10 (Python 3.12, tz 2026f): 496 names with the system database only, 597 with this package only or with both; `Egypt`, `US/Eastern` and `Zulu` are refused on the first and accepted on the other two. | Optional. An image without a system database needs it; the PR that adds it pins it and records it in `scripts/licence_policy.json`. Installing it next to a system database widens the accepted names, and a stored company zone can be refused after an image changes its tz source (fails closed), so pin the tz source when an image is built. |
| **Unicode `confusables.txt`** (UTS #39 data file) | [unicode.org/Public/security/latest/confusables.txt](https://www.unicode.org/Public/security/latest/confusables.txt) (accessed 2026-12-03) | Unicode 18.0.0 (file header date 2026-08-06); vendored byte for byte, SHA-256 `6ed3ee967c9dfdf6677d563c9985182fbc50a2efb7d6059cd57b2e2ce18f5b92` | Unicode License V3 (text in `services/discovery/connectors/confusables/LICENSE-UNICODE.txt`, from https://www.unicode.org/license.txt, accessed 2026-12-03) | Look-alike (confusable) detection of names and domains in the discovery connectors (DSC-020, Q-93): `skeleton` and `script_flags` in `services/discovery/connectors/sanitise.py`. | Data file under a permissive licence; keep the licence text beside the file. Detection only, display text is never rewritten with it. The loader refuses to run on a hash mismatch. See `services/discovery/connectors/confusables/PROVENANCE.md`. |
| **Lucide icons** | [github.com/lucide-icons/lucide](https://github.com/lucide-icons/lucide) (LICENSE read 2026-11-18) | 1.84.0 (pinned in `web/marketing/package.json`); added to web/app as npm `lucide-react` 1.75.0 (ISC, WEB-029, placeholder navigation icons until the brand icon set exists) | ISC; 130-odd icons derived from Feather are MIT (Cole Bemis) | Outline icon set for the web app and marketing site (brand: 24 px, 1.75 px stroke, BRD-012). | Permissive. Keep both licence texts in the third-party notices that ship with the web bundle. Pin the version when the package is added. Directional icons mirror in RTL by our component, not by the library. Icons are used as-is; no logos of third parties. |

### 1b-ii. Typefaces (BRD-011)

Cairo and Readex Pro are bundled as subset WOFF2 files in `web/app/public/fonts/` and served by both `web/app` and the Studio (`/fonts/fonts.css`, WEB-028); no runtime Google Fonts request. The rows record licence and the boundary for self-hosting; the pinned upstream file and its hash are recorded per row. Licence check: [docs/brand/font-licence-check.md](../brand/font-licence-check.md), accessed 2026-11-21.

| Component | Upstream / source | Pinned version | Licence | Role / Why used | Boundary & compliance notes |
|---|---|---|---|---|---|
| **Readex Pro** | [fonts.google.com/specimen/Readex+Pro](https://fonts.google.com/specimen/Readex+Pro); [OFL.txt](https://github.com/ThomasJockin/readexpro) (accessed 2026-11-21) | Subset WOFF2 in `web/app/public/fonts/` (WEB-028); upstream google/fonts `ofl/readexpro/ReadexPro[HEXP,wght].ttf` at commit `a2c83daed9bc723922de8d0a9512990bd3d91df4` (TTF SHA-256 `268bba7e1e8f3b14d798b3fb0e40ebaa3fc39308c9ac0020e2faf6df181cc30e`, accessed 2026-11-25); variable wght 160 to 700 | SIL OFL 1.1 (OFL.txt: "licensed under the SIL Open Font License, Version 1.1"). Reserved Font Name: 'RevReading Lexend' | Interface and body text in `web/app` and `web/marketing` (`--font-body`); the tax invoice print format (ERP-007). | Embedding in PDFs and self-hosted webfonts are permitted (OFL FAQ 1.12, 2.1, accessed 2026-11-21). Subsetting or format conversion is a modification. The RFN is "RevReading Lexend", not "Readex Pro", so the subset keeps the name "Readex Pro"; the RFN must not appear in the subset (checked) and OFL.txt ships with each file. Verified 2026-11-25 on the pinned file: Arabic-Indic digits U+0660 to U+0669 present, Extended U+06F0 to U+06F9 absent, U+063B to U+063F absent (same gap in both fonts), no `tnum` (Western digits proportional), no riyal sign. The web subset also lacks U+063B to U+063F and U+06F0 to U+06F9; see `docs/brand/font-licence-check.md`. |
| **Cairo** | [fonts.google.com/specimen/Cairo](https://fonts.google.com/specimen/Cairo); google/fonts `ofl/cairo/Cairo[slnt,wght].ttf` and [OFL.txt](https://github.com/google/fonts/tree/a2c83daed9bc723922de8d0a9512990bd3d91df4/ofl/cairo) at commit `a2c83daed9bc723922de8d0a9512990bd3d91df4` (accessed 2026-11-23) | Subset WOFF2 in `web/app/public/fonts/` (WEB-028) and build-time input for the wordmark, from that commit (TTF SHA-256 `667c987182391c91f4e57a2f455b1794fb5e3ee6ca4ef3383e86bb690fa9c964`); variable wght and slnt | SIL OFL 1.1 (OFL.txt: Copyright 2009 The Cairo Project Authors, https://github.com/Gue3bara/Cairo). No Reserved Font Name | Headings (`--font-heading`) in product, site and documents, and the outlined Seshna wordmark: `docs/brand/tools/build_logo.py` outlines it at wght 700 into `docs/brand/logo/*.svg` (ADR-0066, BRD-014). | Self-hosted as a subset WOFF2 (Cairo 500 to 600) with OFL.txt in `web/app/public/fonts/` and provenance in `docs/brand/font-provenance.md` (WEB-028); the outlined wordmark is artwork. No RFN. Verified 2026-11-25 on the pinned file: Arabic-Indic digits present, U+063B to U+063F absent (37 of 42 letters), no `tnum` (Western digits tabular by default), no riyal sign; see `docs/brand/font-licence-check.md`. |
| **Alexandria** | [fonts.google.com/specimen/Alexandria](https://fonts.google.com/specimen/Alexandria); [OFL.txt](https://github.com/google/fonts/tree/main/ofl/alexandria) (accessed 2026-11-21) | Not bundled; variable wght 100 to 900 (Google Fonts METADATA, accessed 2026-11-21) | SIL OFL 1.1 (OFL.txt: "licensed under the SIL Open Font License, Version 1.1"). No Reserved Font Name | Retired from the brand by ADR-0066 (2026-11-23): Cairo replaces it for headings and the wordmark. Still named in the print format stack until its owner switches it; the Studio page no longer names it (WEB-028). | Same OFL terms for embedding and self-hosting; no RFN, so subsetting needs no rename but keep OFL.txt. Arabic-Indic digits UNVERIFIED. |
| **Noto Sans Arabic** | [fonts.google.com/noto/specimen/Noto+Sans+Arabic](https://fonts.google.com/noto/specimen/Noto+Sans+Arabic); [OFL.txt](https://github.com/google/fonts/tree/main/ofl/notosansarabic) (accessed 2026-11-21) | Not bundled | SIL OFL 1.1 (OFL.txt, Copyright 2022 The Noto Project Authors). No Reserved Font Name | Named as a fallback in the print format `font-family` stack only (ERP-007). Not used in the web CSS. | Embedding permitted. Only a fallback name today; if the print format ships it, bundle with OFL.txt. Glyph coverage of Arabic-Indic digits and the SAR symbol UNVERIFIED. |
| **DejaVu Sans** | [dejavu-fonts.github.io](https://github.com/dejavu-fonts/dejavu-fonts) (LICENSE read 2026-11-21) | Not bundled | Bitstream Vera licence (permits redistribution; modified copies must not use the words "Bitstream" or "Vera") | Named as a fallback in the print format `font-family` stack only (ERP-007). | Permissive. Only a fallback name today; if bundled, keep the licence notice. |

Arial is also named in the print format stack. It is a Microsoft font, not licensed by this register, and is not bundled; the licence position is UNVERIFIED and it should be removed from the stack or replaced with a bundled fallback before print formats ship (see the check file).

### 1b-iii. Web dependencies (WEB-030, Q-121)

Every direct dependency in `web/package.json`, `web/app/package.json` and `web/marketing/package.json`, with the licence read from the installed package's own `package.json` on 2026-12-03. Versions equal the lockfile pins. The transitive tree is UNVERIFIED; the dependency licence scan (LEG-004) covers it. Add a row here in the PR that adds a dependency.

| Component | Pinned version | Licence | Where | Notes |
|---|---|---|---|---|
| **next** | 16.4.6 | MIT | app, marketing (runtime) | Static export only (ADR-0022). |
| **next-intl** | 4.15.1 | MIT | app, marketing (runtime) | Every user-facing string goes through it. |
| **react**, **react-dom** | 19.3.1 | MIT | app, marketing (runtime) | |
| **lucide-react** | 1.84.0 | ISC | marketing (runtime) | The Lucide row in section 1b carries the same pin. Keep the Lucide and Feather (MIT) notices in the shipped bundle. |
| **@fontsource/cairo**, **@fontsource/readex-pro** | 5.3.0 | OFL-1.1 (package metadata) | marketing (runtime) | The font files carry the SIL Open Font Licence; see section 1b-ii and docs/brand/font-licence-check.md. |
| **typescript** | 5.9.3 | Apache-2.0 | all (dev) | Build time only; not shipped. |
| **vitest** | 4.1.12 | MIT | root, marketing (dev) | Build time only. |
| **eslint**, **@eslint/js**, **typescript-eslint** | 9.39.5, 9.39.5, 8.73.0 | MIT | root (dev) | Build time only. |
| **axe-core** | 4.14.1 | MPL-2.0 (package metadata, read 2026-12-17) | root (dev) | QA-014 automated accessibility test (`web/app/src/ui/axe.test.tsx`). Build and test time only; unmodified, not bundled, not shipped, so the MPL file-level copyleft is not triggered. Needs the founders' acknowledgement of the weak-copyleft licence in the PR review. |
| **@types/node**, **@types/react**, **@types/react-dom** | 20.19.43, 19.3.0, 19.3.0 | MIT | app, marketing (dev) | Type declarations; not shipped. |

### 1c. Planned libraries (not installed)

Recorded ahead of first use under ADR-0044 (Proposed). Not in any lockfile yet; the exact pin is set and this row updated by the PR that installs it (OPR-020, WEB-026).

| Component | Upstream / source | Pinned version | Licence | Role / Why used | Boundary & compliance notes |
|---|---|---|---|---|---|
| **ag-ui-protocol** (planned) | [github.com/ag-ui-protocol/ag-ui](https://github.com/ag-ui-protocol/ag-ui), PyPI [`ag-ui-protocol`](https://pypi.org/project/ag-ui-protocol/) (accessed 2026-11-18) | Not installed; latest seen 1.0.0 (2026-09-17) | MIT (PyPI `license_expression`, accessed 2026-11-18) | Python event types and SSE encoder for the agent stream endpoint (ADR-0044). | Owned by CopilotKit; single-vendor risk, fallback in ADR-0044 item 8. Transport only; no CopilotKit runtime or integrations (advisory GHSA-chx5-hp6j-gv92 hit `ag-ui-adk`, which we do not use). Transitive dependencies UNVERIFIED until installed. |
| **@ag-ui/client** (planned) | [github.com/ag-ui-protocol/ag-ui](https://github.com/ag-ui-protocol/ag-ui), npm [`@ag-ui/client`](https://www.npmjs.com/package/@ag-ui/client) (accessed 2026-11-18) | Not installed; latest seen 1.0.5 (release 2026-11-17) | MIT (repo `packages/client/package.json`, accessed 2026-11-18) | Browser client for the agent stream in `web/app` (ADR-0044). | Owned by CopilotKit; no CopilotKit UI components. Keep the licence text in the third-party notices of the web bundle. Transitive dependencies UNVERIFIED until installed. |

### 1d. Licence exceptions enforced in CI (QA-031)

The allow-list is MIT, Apache-2.0, BSD (0BSD, 2-Clause, 3-Clause), ISC and MPL-2.0, plus OFL-1.1 for font packages (ADR-0076 item 9, Proposed). `scripts/check_licences.py` reads `scripts/licence_policy.json` and fails any dependency outside it. Every SPDX id in an expression must be reviewed: an unknown id, `NOASSERTION` or a made-up id fails even inside an `OR`. AGPL (all versions), SSPL, BUSL, Elastic, PolyForm and Commons-Clause fail wherever they appear (also as an `OR` alternative, inside `WITH`, or with an exception). GPL is not acceptable as the chosen licence but is allowed as an unchosen `OR` alternative (`MIT OR GPL-3.0-or-later` passes). `WITH` operands must be in the policy's `withExceptions`. A package may use another licence only through an exception in the policy whose `register` key is the first column of a row in this table; the row must name the exception's package pattern and licence in backticks, and a key found only elsewhere in this file (for example in section 2) does not count. LGPL is allowed only this way. Licences below are from the packages' own metadata (`npm view <name>@<version> license`, read 2026-12-02).

npm completeness: the `pnpm licenses list --json` report is checked against `web/pnpm-lock.yaml`. A lockfile package missing from the report fails unless it is platform-restricted (`os`, `cpu`, `libc` or optional) and matches a `platformPackages` entry in the policy, whose licence is then checked like any other. Python: an exact pin (`==X`) must be one of the versions recorded in the policy; a non-exact spec (`>=X`) is allowed and the licence is recorded per package name, not re-checked per release. Options, local paths, archives and direct URLs in requirements fail as unsupported.

**Not covered by `check_licences.py`:** transitive Python dependencies (no Python lockfile yet; `scripts/check_licence_inventory.py` (QA-027) checks the resolved inventory in CI instead; a `uv.lock`, `poetry.lock`, `Pipfile.lock` or `pylock*.toml` fails the check until supported), Python packages installed by `pip` inside Dockerfiles or workflows, and the apps inside the engine image (QA-028). Licences in the policy are recorded by hand.

| Register key | Packages | Licence | Where it is used | Why it is acceptable |
|---|---|---|---|---|
| sharp-libvips | `@img/sharp-libvips-*` (platform builds) | `LGPL-3.0-or-later` | Native image library loaded by `sharp`, an optional dependency of Next.js image tooling in `web/` | Unmodified, dynamically loaded, never statically linked; we ship no modified copy. |
| sharp-win32 | `@img/sharp-win32-*` | `LGPL-3.0-or-later` (with Apache-2.0) | Windows prebuilds of `sharp`, optional; not installed on Linux CI or macOS | libvips is shipped inside the package (how it is linked is UNVERIFIED); we never install, modify or redistribute it. Review before any Windows build is shipped. |
| sharp-wasm32 | `@img/sharp-wasm32` | `LGPL-3.0-or-later` (with Apache-2.0 and MIT) | WebAssembly prebuild of `sharp`, optional; not installed on our targets | Same as sharp-win32: unmodified, optional, UNVERIFIED linkage; review before use. |
| typing-extensions | `typing_extensions` | `PSF-2.0` | Transitive Python dependency of pydantic (QA-027 resolved inventory) | PSF-2.0 is a permissive licence with no copyleft; library only, not modified. |
| minimatch | `minimatch` | `BlueOak-1.0.0` | Build and lint tooling in `web/` | Permissive, notice-only; not shipped to browsers. |
| isaacs | `@isaacs/*` | `BlueOak-1.0.0` | Build and lint tooling in `web/` | Permissive, notice-only; not shipped to browsers. |
| argparse (npm) | `argparse` | `Python-2.0` (PSF) | ESLint's YAML loader in `web/` | Permissive; dev tooling only. |
| caniuse-lite | `caniuse-lite` | `CC-BY-4.0` | Browser-support data read at build time | Data with attribution only; not shipped. |
| csstools-color-helpers | `@csstools/color-helpers` | `MIT-0` | Transitive dependency of `jsdom` (web unit tests, WEB-027) | MIT-0 is MIT without the attribution condition, so it is more permissive than MIT; dev and test tooling only, not shipped. |

### 1e. Python packages recorded for the licence scanner (QA-027)

One row per package named in `scripts/licence_policy.json` (`python`), checked by `scripts/check_licence_inventory.py` (ADR-0074 rule 7). Licences are from package metadata on the PyPI project page or the installed distribution (Werkzeug and flit_core: BSD-3-Clause per the rows in section 4; the others read from `License-Expression` of the installed release, 2026-12-03; pip-audit's Apache-2.0 is from memory of its PyPI page, UNVERIFIED until re-read). Packages already rows elsewhere in this register are listed again so the scanner finds one row per name.

| Package | Role | Licence | Boundary notes |
|---|---|---|---|
| **jsonschema** | Contract validation in services and evals | MIT | Library, not distributed with customer exports. |
| **pytest** | Test runner in CI | MIT | Test only. |
| **pytest-xdist** | Parallel test workers in CI (GOV-049) | MIT | Test only. |
| **pydantic** | Models in services | MIT | Library. |
| **pymysql** | Engine database client in tests and tools | MIT | Library. |
| **flit_core** | Build backend for the headless engine image (ERP-020) | BSD-3-Clause | Pinned 3.12.0 by wheel hash in `infra/dev/docker/Dockerfile`. |
| **werkzeug** | Engine guard tests (ERP-020) | BSD-3-Clause | Pinned 3.1.3. |
| **fastapi** | HTTP routes of the Operate service and their tests (OPR-027) | MIT | Library; `License-Expression` of release 0.165.2, read 2026-12-06. Unpinned in CI, so the per-name licence applies. |
| **httpx** | Test client for the Operate routes (OPR-027) | BSD-3-Clause | Test only; `License-Expression` of release 0.29.0, read 2026-12-06. |
| **referencing** | JSON Schema reference resolution in tests | MIT | Test and tool use. |
| **rfc3339-validator** | Date-time format checking of the connector schemas in contract tests (DSC-022) | MIT | Test use only, pinned to 0.1.4 in `services/blueprint/requirements.txt` and in the `contracts` CI job install (`.github/workflows/tests.yml`). Licence read at [pypi.org/project/rfc3339-validator](https://pypi.org/project/rfc3339-validator/) (PyPI metadata: MIT, classifier `OSI Approved :: MIT License`; source [github.com/naimetti/rfc3339-validator](https://github.com/naimetti/rfc3339-validator)), accessed 2026-12-05, version 0.1.4. Its one dependency `six` is MIT (PyPI metadata, 1.17.0, same date). Added by fix-f on PR #394: outside the PR's original files, needed because the install command is. |
| **cryptography** | ed25519 signature check of country pack records (CMP-042) | Apache-2.0 OR BSD-3-Clause | Library, verification only, pinned 51.0.1; details in section 1b. |
| **pip-audit** | Dependency vulnerability audit in CI | Apache-2.0 | CI only, pinned 2.9.0. |

### 1a. Approved `app_license` values for our in-process engine apps (ADR-0074 rule 8, LEG-021)

| Value | Applies to | Status |
|---|---|---|
| `GPL-3.0-or-later` | Every app of ours that loads into the engine process (`apps/engine/*`, `components/*`) | Approved by Eldon 2026-12-03, [ADR-0083](../decisions/ADR-0083-in-process-app-licence-gpl-3-or-later.md). A label only until LEG-001 and LEG-002 close; the change engine module above stays "Proprietary / Founder contribution" until then. No licence file in code changes yet. "TBD" is never allowed (QA-029). |

### 1f. GPL Python packages allowed in the engine image only (QA-043)

Both founders agreed on 2026-12-10 ([PR #654](https://github.com/EldonsLogic/Orrery/pull/654) comments) that these three GPL packages are allowed in the engine image, and nowhere else. **Lawyer to confirm; none has yet.** `scripts/check_engine_image_licences.py` names them in `GPL_OK`; any other GPL package outside ERPNext, HRMS, Webshop and MariaDB still fails. That running the image as SaaS only, without conveying it (ADR-0002), creates no GPL duty is INFERENCE ([gpl-saas-boundary.md](../research/gpl-saas-boundary.md)). Licences are PyPI metadata of the version in the image, accessed 2026-12-10; upstream licence files were not read.

| Component | Upstream / source | Pinned version | Licence | Role / Why used | Boundary & compliance notes |
|---|---|---|---|---|---|
| **frappe-bench** | [PyPI release](https://pypi.org/project/frappe-bench/5.31.1/), [github.com/frappe/bench](https://github.com/frappe/bench) | 5.31.1 | GPL-3.0-only | Builds and runs the engine. | Engine image only. Lawyer to confirm. |
| **barcodenumber** | [PyPI release](https://pypi.org/project/barcodenumber/0.5.0/) | 0.5.0 | GPL-3 (whether "only" or "or later" is UNVERIFIED) | Checks product barcodes. | Engine image only. Lawyer to confirm. |
| **Unidecode** | [PyPI release](https://pypi.org/project/Unidecode/1.3.8/) | 1.3.8 | GPL v2 or later (PyPI classifier GPLv2+; the licence field says only GPL) | Turns non-Latin text into Latin letters when a chart of accounts is created. | Engine image only. Lawyer to confirm. |

## 2. Forbidden components

Never installed in the engine image, vendored, or used as a base. AGPL-3.0 section 13 ([licence text, upstream copy](https://raw.githubusercontent.com/frappe/crm/develop/LICENSE), accessed 2026-12-02) requires offering source to every user who interacts with a modified version over a network, which conflicts with our SaaS architecture, the invisible engine (ADR-0016) and our proprietary services (ADR-0080). Source for the list: `docs/research/gpl-saas-boundary.md` rule 7 (branch `leg-006-gpl-saas-research`). Each licence was re-checked with the GitHub licence API (`https://api.github.com/repos/<owner>/<repo>/license`) on the access date shown; all ten returned `AGPL-3.0`, so none is UNVERIFIED.

| App | Licence | SPDX | Source (licence file) | Accessed |
|---|---|---|---|---|
| **Frappe CRM** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/crm](https://github.com/frappe/crm/blob/develop/LICENSE) | 2026-11-27 |
| **Frappe Helpdesk** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/helpdesk](https://github.com/frappe/helpdesk/blob/develop/LICENSE) | 2026-11-27 |
| **Frappe Insights** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/insights](https://github.com/frappe/insights/blob/develop/license.txt) | 2026-11-27 |
| **Frappe Gameplan** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/gameplan](https://github.com/frappe/gameplan/blob/develop/LICENSE) | 2026-11-27 |
| **Frappe LMS** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/lms](https://github.com/frappe/lms/blob/develop/license.txt) | 2026-11-27 |
| **Frappe Drive** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/drive](https://github.com/frappe/drive/blob/develop/LICENSE) | 2026-11-27 |
| **Frappe Print Designer** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/print_designer](https://github.com/frappe/print_designer/blob/develop/license.txt) | 2026-11-27 |
| **Frappe Books** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/books](https://github.com/frappe/books/blob/master/LICENSE) | 2026-11-27 |
| **Frappe Press (the code behind Frappe Cloud)** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/frappe/press](https://github.com/frappe/press/blob/develop/license.txt) | 2026-11-27 |
| **lavaloon ZATCA app (`ksa_compliance`)** | GNU Affero GPL v3.0 | AGPL-3.0 | [github.com/lavaloon-eg/ksa_compliance](https://github.com/lavaloon-eg/ksa_compliance/blob/master/LICENSE) | 2026-11-27 |

## 3. Infrastructure base containers

| Component | Upstream / image | Pinned version | Licence | Role / Why used | Boundary notes |
|---|---|---|---|---|---|
| **MariaDB** | `mariadb` official Docker image | 11.4 | GNU GPL v2.0 | Primary relational database for engine tenant sites. | Standard server backend; isolated network in Docker (upgraded from EOL 10.6 under ERP-024). |
| **Redis** | `redis` official Docker image | 7.2.7-alpine | BSD-3-Clause (source; counsel review pending) | Cache and background queue broker for Frappe bench. | The dev image is pinned by digest. [Upstream source licence](https://github.com/redis/redis/blob/7.2.7/COPYING), accessed 2026-11-11; image contents and legal interpretation remain UNVERIFIED (Q-15). |

### 3b. CI tools (not shipped)

| Component | Upstream / source | Pinned version | Licence | Role / Why used | Boundary notes |
|---|---|---|---|---|---|
| **Grype** | [github.com/anchore/grype](https://github.com/anchore/grype), [LICENSE](https://github.com/anchore/grype/blob/v0.122.1/LICENSE) (accessed 2026-12-10) | 0.122.1, release archive pinned by SHA-256 in `.github/workflows/engine-image-vulnerabilities.yml` | Apache-2.0 | Scans the built engine images for known vulnerabilities (INF-006). | CI only, run unmodified; in no image or service of ours. Downloads its vulnerability database from `grype.anchore.io` at run time; the terms of that data are UNVERIFIED. |

## 4. Verification and maintenance

ERP-020 headless build dependency: `flit_core` 3.12.0, BSD-3-Clause. This is the
app's existing PEP 517 build backend, preinstalled by immutable wheel hash so
startup can install the mounted app with no package index or build isolation.
Source and licence: [PyPI release metadata](https://pypi.org/project/flit-core/3.12.0/),
accessed 2026-11-19. No upstream source is copied into this repository.

ERP-020 CI dependency: Werkzeug 3.1.3, BSD-3-Clause (package metadata).
The engine already uses Werkzeug; the standalone guard tests install it explicitly.
Source: [PyPI release metadata](https://pypi.org/project/Werkzeug/3.1.3/),
accessed 2026-11-19. No source is copied into this repository.

1. Version pins are tested in `infra/dev/docker` (ERP-001) before promotion to production.
2. Any newly adopted Frappe app or Python/Node library must be added to this register before merging to `main`.
3. GPL boundaries: for SaaS-only delivery they are answered by [gpl-saas-boundary.md](../research/gpl-saas-boundary.md) plus counsel's written answer on [ADR-0074](../decisions/ADR-0074-gpl-boundary-research-and-narrow-counsel.md) uncertainties 3 to 6 (LEG-006), with its rules enforced. ADR-0074 rule 7 makes this register the allowlist for apps, pip and npm packages and container images, beside a blocklist (AGPL, unknown licences), checked by QA-027 and QA-028. Counsel reviews before anything that conveys a copy (LEG-017).
4. Re-check licences at every engine bump: re-read the licence files of Frappe, ERPNext, HRMS and every added app with the GitHub licence API, and record the date here. A move of any of them to AGPL blocks the bump until a new ADR decides. The Frappe apps in section 2 are already AGPL (GitHub licence API, accessed 2026-11-27). Last re-read (ERP-040, after the INF-006 bump), accessed 2026-12-18: the GitHub licence API ([frappe v15.131.0](https://api.github.com/repos/frappe/frappe/license?ref=v15.131.0), [erpnext v15.129.2](https://api.github.com/repos/frappe/erpnext/license?ref=v15.129.2), [hrms v15.64.8, unchanged](https://api.github.com/repos/frappe/hrms/license?ref=v15.64.8)) reports MIT, GPL-3.0 and GPL-3.0 as before, and the raw files ([frappe LICENSE](https://raw.githubusercontent.com/frappe/frappe/v15.131.0/LICENSE), [erpnext license.txt](https://raw.githubusercontent.com/frappe/erpnext/v15.129.2/license.txt)) are byte-identical to those at v15.126.0 and v15.124.5. No licence changed. The psycopg2 pin (`psycopg2-binary~=2.9.1`) is unchanged in [frappe pyproject.toml at v15.131.0](https://raw.githubusercontent.com/frappe/frappe/v15.131.0/pyproject.toml). The pip and npm licence fields of the engine's other packages were not re-read.

WEB-027 test dependency: `jsdom` 26.1.0, MIT, pinned in `web/package.json` devDependencies. Source and licence: [npm package metadata](https://registry.npmjs.org/jsdom/26.1.0) and [github.com/jsdom/jsdom](https://github.com/jsdom/jsdom/blob/main/LICENSE.txt), accessed 2026-12-04. Boundary: unit tests only (it renders components in Vitest); never imported by app code and not shipped to browsers. Its transitive `@csstools/color-helpers` is recorded in section 1d. No source is copied into this repository.
