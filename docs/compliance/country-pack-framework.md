# Country pack framework

Status: draft
Owner: partner
Related: [ADR-0015](../decisions/ADR-0015-country-packs-calendars-locale.md), [ADR-0024](../decisions/ADR-0024-four-phase-1-markets.md), [country-packs.md](../architecture/country-packs.md), [calendars-and-locale.md](../architecture/calendars-and-locale.md), [country-matrix.md](country-matrix.md)

## 1. Scope and markets
A **Country Pack** is a versioned, rigid-zone configuration bundle (`kind: rigid`) that supplies country-specific statutory metadata and company locale defaults so the rest of the platform remains country-neutral. Per [ADR-0024](../decisions/ADR-0024-four-phase-1-markets.md), phase-1 operating markets are Saudi Arabia (`SA`), the United Arab Emirates (`AE`), Egypt (`EG`), and Qatar (`QA`), with no fixed launch order. Country packs hold declarative metadata, references, and defaults only; deterministic tax, ledger, e-invoicing, and payroll maths live in separate human-reviewed engine/component code ([ADR-0031](../decisions/ADR-0031-rigid-zone-code-authorship.md)).

## 2. Pack contents and disk layout
Packs live on disk under a configured packs root:

```text
<packs_root>/
  <country_code_lower>/      # sa | ae | eg | qa
    <semver>/                # e.g. 0.1.0
      pack.json              # validated against pack.schema.json
      manifest.json          # companion component manifest (component.manifest.schema.json)
      evidence.json          # per-fact sources, evidence labels, pending refs, Arabic review state
      strings.json           # optional i18n labels, only when manifest.json names it in i18n.stringsFile
```

`evidence.json` holds the sources for every fact in `pack.json`, because `pack.schema.json` has no per-fact evidence field and caps `notes` at 500 characters. It is the only place for a pack's sources: no `SOURCES.md` or README source table beside a pack. One format for every pack (the UAE and KSA packs set it):
- `packId` and `version` equal the pack's; `purpose` says where the evidence comes from.
- `facts[]`: `paths` (dotted paths into `pack.json`), `claim`, `status`, optional `ref` (a repo doc, ADR or contract) and optional `sources[]` (`url`, either `accessed` as YYYY-MM-DD or `"read": false`, optional `note` — required when `"read": false`). `status` is one of `VERIFIED-OFFICIAL`, `SECONDARY` (needs accountant sign-off for production, Q-560), `UNVERIFIED` or `PLATFORM-DEFAULT` (a platform choice, not a statutory claim). A converted pack may add `recordedStatus` with the original status text verbatim.
- Every source has an HTTPS URL with a hostname and no whitespace, and either an `accessed` date (a valid calendar date in YYYY-MM-DD form no later than today) or `"read": false`, never both. A source that was not fetched or read in full (search excerpt, snippet) carries `"read": false`, a `note` saying why, and no `accessed` date. `VERIFIED-OFFICIAL` and `SECONDARY` both need at least one read source (one with an access date); `PLATFORM-DEFAULT` needs a nonempty `ref`.
- `pendingRefs[]` (`path`, `value`, `blockedBy`) lists every reference that does not resolve yet; `goLiveBlockers[]` lists blockers with the `requires` entry copied into the manifest; `factsOutsideSchema[]` keeps researched facts the schema has no field for; `arabicLabels[]` (`file`, `path`, `text`, `review`, `rule`) lists every Arabic string in the pack, manifest and strings file with its review state (ADR-0033).

The shared test `components/compliance/country_pack/tests/test_country_packs.py` enforces this for every pack under the packs root: every leaf of the locked and locale areas has an evidence entry, labels and access dates follow the rules above, the components a pack references equal its manifest `requires`, pack `status` equals the manifest certification level, `evidenceStatus` stays `unverified` while pending refs exist, locked values, `notes` and `name` hold no rate-like digits, and every manifest `provides` one `country.<code>.pack_metadata` capability with the shared loader function as its artifact. Each pack keeps its own test module for pack-specific facts.

Every `pack.json` declares eight areas (`additionalProperties: false` throughout):

| Area | Key | Contents | Override status |
|---|---|---|---|
| Identity & status | `packId`, `componentId`, `countryCode`, `version`, `status`, `evidenceStatus`, `name` | Country ISO code, component id (`country.<code>`), semver, certification state, evidence flag, bilingual `ar`/`en` name | **Locked** |
| Chart of accounts | `coaTemplate` | `componentId`, `artifactRef`, `versionRange` pointing to the country's CoA component | **Locked** |
| Tax profile | `tax` | `vatSupported`, `taxCodesRef` (engine template/component ref, no inline tax rates or maths), `filingPeriods`, `roundingRule`, `vatNumberPattern`, `crNumberPattern` | **Locked** |
| E-invoicing | `eInvoicing` | `required`, `mode`, `authority`, `componentId`, `mandatoryDocumentLanguages`, `archiveRetentionYears` | **Locked** |
| Calendar & week defaults | `localeDefaults` | `timezone`, `calendar` (`primary`, `secondaryDisplay`), `week` (`startDay`, `weekendDays`), `workingTime` (`workDays`, `hours`, `reducedPeriods`), `fiscalYear`, `holidays` (`calendarRef`, `announcedDates`), `numberSystem`, `currency` | **Overridable** (except `holidays.calendarRef`, `currency`, and pack-locked `fiscalYear`) |
| Formats | `formats` | `currency`, `currencyDecimals`, `gregorianDateFormat`, `hijriDateFormat`, `numberSystem`, `decimalSeparator`, `thousandsSeparator` | **Locked** (`numberSystem` overridable in UI via `localeDefaults.numberSystem`) |
| Payroll / WPS hooks | `payrollHooks` | `wpsEnabled`, `wpsFormatRef`, `socialInsuranceRef`, `eosbRuleRef` (disabled/null where v1 payroll is out of scope) | **Locked** |
| Print formats | `printFormats` | `legalLayoutPrecedence: true`, `mandatoryLanguages`, `templates` (`kind`, `templateRef`, `componentId`) | **Locked** (legal layout always wins over tenant branding, [ADR-0014](../decisions/ADR-0014-theming-and-tenant-branding.md)) |

## 3. Overridable vs locked settings (fail-closed)
Each pack declares `overridesPolicy`:
- `overridablePaths`: explicit allowlist of dotted paths inside `localeDefaults` that a company profile may override (typically `timezone`, `calendar.primary`, `calendar.secondaryDisplay`, `week.startDay`, `week.weekendDays`, `workingTime.workDays`, `workingTime.hours`, `workingTime.reducedPeriods`, `fiscalYear`, `holidays.overrides`, `numberSystem`).
- `lockedPaths`: explicit denylist of non-overridable paths (`countryCode`, `packId`, `version`, `componentId`, `coaTemplate`, `tax`, `eInvoicing`, `formats`, `payrollHooks`, `printFormats`, `holidays.calendarRef`, `currency`). A pack whose `overridablePaths` and `lockedPaths` overlap fails validation.
- `constraints`: optional guardrails (`fiscalYearLocked`, `allowedFiscalYearTypes`, `allowedCurrencies`, `allowedTimezones`).

Merge semantics:
1. **Default-deny:** Any override key matching `lockedPaths` or absent from `overridablePaths` is **rejected** (`OverrideRejectedError`), never silently ignored. A key that holds a dot, at any depth, and a top-level key that is neither a `localeDefaults` key nor a locked path are refused with code `invalid_locale_keys` (CMP-025); an empty object is refused with `invalid_company_locale` instead.
2. **Deep merge for objects, whole replacement for scalars/lists:** Matches Blueprint locale resolution (`services/blueprint/validator/defaults.py`).
3. **Post-merge invariants:** Resolved `timezone` must be a valid IANA zone (`zoneinfo`), `workDays` and `weekendDays` must be disjoint, `workingTime.hours.from < workingTime.hours.to`, non-overlapping `fixed_dates` reduced periods, valid `holidays.overrides` actions (`add`, `remove`, `move`), and constraint compliance. On the fiscal year, a Hijri fiscal year needs the company's own `type`, `startMonth` and `startDay` (Q-888), and a fiscal-year start must exist in every year.
4. **Unknown country or missing pack:** Fails closed (`UnknownCountryError` / `PackNotFoundError`). No silent fallback to another country or hardcoded defaults.

## 4. Selection by Blueprint company profile
In [blueprint.schema.json](../../contracts/blueprint.schema.json) (`0.2.0`), `company.country` (`SA`, `AE`, `EG`, `QA`) names the country, `compliance.countryPack` (`{ id, version }`) pins the pack, and `company.locale` carries per-company overrides. Because `contracts/` is owned by `eldon`, the loader in `components/compliance/country_pack/` takes explicit input parameters (`country_code`, optional `pack_id`, `version`, `company_overrides`) rather than reading or mutating `contracts/`.

### Proposed Blueprint schema updates (pending `contracts/` review)
Raised in [open-questions.md](../open-questions.md) (`Q-289`, owner `eldon`):
1. Optional `company.countryPackSelector` (`{ packId, versionRange }`) or keeping `compliance.countryPack` as canonical with `versionRange` support for discovery-stage pack selection.
2. Delegate `company.crNumber` and `company.vatNumber` format validation from KSA-only regex (`^[0-9]{10}$`) to the selected pack's `tax.crNumberPattern` / `tax.vatNumberPattern`.
3. Enforce pack locking on `company.locale.currency` and `company.locale.holidays.calendarRef` during Blueprint validation unless unlocked by `overridesPolicy`.
4. Extend `compliance.eInvoicing.mode` and `compliance.payroll.socialInsurance` enums (or make them pack-validated strings) so `QA` and `EG` are not constrained to KSA/UAE literals.

## 5. Versioning and upgrade of packs
- Packs use semantic versioning (`MAJOR.MINOR.PATCH`):
  - **Patch (`x.y.Z`)**: non-breaking fixes (label corrections, announced holiday date additions).
  - **Minor (`x.Y.0`)**: backward-compatible additions (new optional tax code ref, new holiday year table, additional print format).
  - **Major (`X.0.0`)**: breaking regulatory or override-policy changes (new mandatory e-invoicing mode, newly locked field, CoA restructuring). `upgradePolicy.migrationRequired` must be `true` with a `migrationNote`.
- **Pinning & rollout:** Tenants pin an exact `version` in their compiled artifact. Upgrades validate stored `company_overrides` against the target pack's `overridesPolicy` (failing closed if a previously allowed field is now locked), run through canary tenants, and apply via the change-engine diff/preview/rollback path.
- **Regulatory evidence:** Pack facts follow [country-matrix.md](country-matrix.md) (`VERIFIED-OFFICIAL`, `SECONDARY`, or `UNVERIFIED` per `evidenceStatus`; no unverified regulatory claim is treated as verified).
- **Release checklist:** a founder fills the [market-pack release checklist](market-pack-release-checklist.md) per market and pack version before release (CMP-032).

## 6. Go-live gate (CMP-034, CMP-035)
`load_country_pack` and `resolve_country_pack` take a keyword `environment`: `"sandbox"`, `"test"` or `"production"`. The default is `"production"`, so a caller that forgets the argument gets the strict gate. Any other value, including a `str` subclass (the check is on the exact type), is refused with `CountryPackError`.
- **Production** refuses a pack (`PackValidationError`, naming every reason) below `certified` (`draft`, `tested`, `reviewed`), with `unverified` evidence, failing the locked-fact checks below, or marked `testOnly: true`. Missing or unusable fact records are refused. Both `certified` and `regulated` require official or accountant-approved `secondary` evidence, the certification record below, and a matching companion manifest. This applies the founders' [Q-560](../open-questions.md) resolution and [ADR-0063](../decisions/ADR-0063-country-pack-certification-record.md) (Proposed implementation record amending ADR-0059 Decision 2's official-only production requirement).
- **Sandbox and test** accept `draft`, `tested`, `secondary` and `unverified` packs without reading certification companions, so existing research-stage packs stay loadable. Synthetic data only: the caller guarantees this; a simulation using real customer figures must use production ([ADR-0059](../decisions/ADR-0059-draft-country-packs-in-sandbox.md)).
- `allow_test_packs` opens `testOnly: true` packs in sandbox and test only. Without it a `testOnly` pack is refused in every environment; with it a `testOnly` pack is still refused in production, pinned or unpinned.
- An unpinned production load picks the highest version (the highest non-test version unless `allow_test_packs` is set) and then applies the gate; it does not fall back to an older certified version past a newer draft or test pack.
- `resolve_country_pack` is the only production entry. The override merger (`_apply_company_overrides`) is private, runs no go-live gate and takes a raw pack, so it is not exported from the package.

The compiler's registry gate covers only `blueprint.components[]`, not `compliance.countryPack`, so any production consumer of a country pack must call the loader with `environment="production"` (the default). Certification follows the resolved [Q-560](../open-questions.md); Q-202 remains a separate regulatory evidence question.

### Locked-fact evidence (production only)
- Always lock `tax`, `eInvoicing` and `payrollHooks` for evidence validation, unioned with the pack's `overridesPolicy.lockedPaths`. Policy locale paths such as `holidays.calendarRef` resolve relative to `localeDefaults`; fact paths must instead name the full pack-root path, such as `localeDefaults.holidays.calendarRef`. A locked path that does not resolve refuses production loading.
- Every leaf value under each locked path needs at least one fact with a known status other than `UNVERIFIED`, naming that leaf or an ancestor. Objects are traversed; arrays (including empty arrays), scalars and nulls are whole leaves, using the shared shipped-pack test helper. Facts for indexed array elements alone do not cover the whole array.
- Any `UNVERIFIED` fact on a locked path, an ancestor or a descendant refuses the pack even if another fact supplies accepted coverage. Every fact path must exist in the pack, including paths outside locked areas; misspelled, malformed or absent paths refuse production loading.
- Every `VERIFIED-OFFICIAL` or `SECONDARY` fact needs a read source with an access date, including facts outside locked areas. Validate every source on those facts using the shared shipped-pack rule: HTTPS URL with a hostname and no whitespace; a valid calendar date in YYYY-MM-DD form no later than today, or `read: false` with a note and no access date. A source whose note says snippet, excerpt or not fetched/read cannot claim to be read. The same source-validation and read-source helper runs in production and the shipped-pack tests. Accountant approval does not replace a read source or relabel any fact.
- Every `PLATFORM-DEFAULT` fact needs a nonempty `ref`; any supplied sources pass the same shared source rule. A default may also back a locked path only if that exact path is on the market's product-choice list (`product_choice_paths.json`, one list per market, [ADR-0067](../decisions/ADR-0067-country-pack-production-blockers-and-product-choice.md)); a listed path authorises neither an ancestor such as `tax` nor a descendant. UAE and Qatar `tax.roundingRule` are listed provisionally and stay inactive in production (no default accepted) until the entry carries a `resolution` (`status`, founder `by`, `at`, evidence `ref`). Saudi and UAE display formats (`formats.numberSystem`, `formats.decimalSeparator`, `formats.thousandsSeparator`, `formats.gregorianDateFormat`) and Saudi `printFormats.legalLayoutPrecedence` and `printFormats.templates` are listed as active display choices (founder decision on #300); any value the e-invoice standard dictates stays statutory. Saudi `tax.roundingRule` is not listed: ZATCA's XML Implementation Standard v1.2 section 10 mandates half-up rounding, so it is a statutory value that needs `VERIFIED-OFFICIAL` evidence citing section 10 or signed `SECONDARY` evidence, never `PLATFORM-DEFAULT` (UNVERIFIED: whether `half_away_from_zero` differs from half-up for negative amounts; for the accountant; see [Q-601](../open-questions.md)). `evidenceStatus: verified_official` also needs a `VERIFIED-OFFICIAL` fact (or a listed default) under every locked leaf.
- **Open blockers (production only).** Every `goLiveBlockers` and `pendingRefs` entry must carry `"resolution": {"status": "resolved", "by": "<founder GitHub login>", "at": "YYYY-MM-DD"}` (exactly these keys; `by` from the `founders` map in `scripts/lanes.json`; `at` a real date, not in the future); an entry without one is open and refuses the pack. An `UNVERIFIED` `factsOutsideSchema` entry must list the pack paths it concerns in `paths`; one with `paths` missing or empty refuses, and so does one that lists a locked path. Resolving records a decision; it does not prove the fix.
- `evidence.json` permits only the keys `packId`, `version`, `purpose`, `facts`, `factsOutsideSchema`, `pendingRefs`, `goLiveBlockers`, `arabicLabels`, `arabicReviewNote`, `certification`. Pack, manifest and evidence files are read with duplicate keys refused; deeply nested files refuse cleanly.

### Certification record (production only)
`evidence.json` carries an optional `certification` object, required for production. Example with **synthetic placeholders only**, not an approval:

```json
{
  "packId": "sa",
  "version": "0.1.0",
  "certification": {
    "accountant": {
      "name": "Synthetic Accountant",
      "market": "SA",
      "signOffRef": "synthetic-signoff"
    },
    "founder": "partner"
  }
}
```

- The certification key set is closed: `certification` requires and permits only `accountant` and `founder`; `accountant` requires and permits only `name`, `market` and `signOffRef`. Unknown keys, including `revoked`, are refused.
- `accountant.name` and `accountant.signOffRef` must be strings containing at least one letter or digit after NFKC normalization and removal of Unicode `Cf` characters; invisible or punctuation-only placeholders are refused. `accountant.market` must equal `pack.json.countryCode` exactly. `signOffRef` identifies the accountant's sign-off for this pack and version, kept in the approved evidence store. Verify the named accountant is qualified for that market and that the sign-off covers the sources and locked facts before publishing. Keep confidential sign-off material outside this public repo.
- `founder` records the approving founder, exactly `eldon` or `partner`. The founder verifies the sign-off reference and trusted adviser sources; a nonempty record alone does not establish professional qualifications or authenticate approval.
- The entire `manifest.json` must validate against `contracts/component.manifest.schema.json`, including formats; unavailable validation dependencies or an unavailable/invalid contract refuse production loading. `manifest.json.id` must equal `pack.json.componentId`, `manifest.json.version` must equal the pack's version, and `manifest.json.certification.level` must equal its `status`. The existing `certification.reviewedBy` array must contain at least one GitHub login; every entry follows the component contract grammar (`[A-Za-z0-9-]{1,39}`) and the letter-or-digit rule above. Refuse a reviewer matching `owner.github` case-insensitively (ADR-0034). `owner.github` and every reviewer must be a founder login from `scripts/lanes.json`, and `certification.founder` must be the founder that `owner.github` maps to (the other founder reviews). Also required: `kind` `rigid`, `certification.touchesLedgerOrTax` true, `lifecycle.status` not `retired`, `certifiedAt` not in the future, and every `requires` entry resolving to a registered provider: a contract-valid manifest under `components/` that matches the component or capability and whose release version satisfies `versionRange` (strict comparator: `||`, single-space AND, `>=` `<=` `>` `<` `=` `^` `~` with full `X.Y.Z`; anything else is refused). This is the reviewer record; do not duplicate it in evidence.
- `evidence.json.packId` and `version` must match the selected pack. Both companions must be readable JSON objects; missing, malformed, wrongly typed or mismatched records fail closed with the offending filename/field. Validation reads only the selected version's sibling files, never a caller-supplied approval.
- This is record validation, not credential verification, signature verification or a substitute for the component publication gate. Only trusted, reviewed pack bundles may be deployed. Existing per-fact evidence labels, read-source rules and pinned `SOURCED_LABELS` stay in force; accountant sign-off never relabels an `UNVERIFIED` fact. No existing pack is promoted by CMP-035.
