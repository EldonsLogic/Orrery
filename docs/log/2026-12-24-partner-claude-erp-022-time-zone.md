# Session log: erp-022-time-zone

Date: 2026-12-24
Author: partner
Tool and model: claude (Claude Opus 5.5, implementation sub-agent of coordinator 259)
Plan IDs: ERP-022

## Summary
ERP-022 hand-timed run finding 2: `scripts/provision_tenant_site.py` wrote time zone, country, language and currency only to site_config.json; the engine reads System Settings (empty) and falls back to Asia/Kolkata. Provisioning now sets System Settings and refuses a site whose zone the engine does not read as its country's; existing sites get a reported repair.

## Files touched
- `scripts/provision_tenant_site.py`: new in-container program `REGIONAL_SETTINGS_PY` (step 5 of provisioning, after the site config holds `country_code`) sets System Settings `time_zone` and `country` from the site's `country_code`, and the language (outright on a new site, only where empty on an existing one), plus the global defaults the desk reads; reads back on a new connection through the engine's `get_system_timezone()`; refuses a System Settings country that disagrees with the site config or a site config country other than the one provisioned; on a site with postings System Settings are never changed and the refusal prints `field: old -> new`; defaults that only lag behind right System Settings are repaired on any site and reported. New mode `--regional-settings-only SITE` for existing sites and after company setup (which can rewrite System Settings).
- `tests/test_erp_003_tenant_provisioning.py`: 11 new tests (the country table matches the adapter's `COUNTRY_DEFAULTS`; provisioning order and fail-closed read-back; the program against a stand-in engine; the repair mode); test_07 call positions moved by one.

## Decisions
- Currency is not set in System Settings: the engine keeps the default currency on the company and Global Defaults written at company setup.
- A site with postings is refused, not repaired: a new zone changes what stored local times mean; a person decides.

## Tokens or cost
Unknown.

## Next step
ERP-022: run `--regional-settings-only` on the run's site (owned by the Local testing thread) and decide its repair, since it has postings.
