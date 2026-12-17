# Session log: web-029-auth-design

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / Claude Sonnet 5.5
Plan IDs: WEB-029

## Summary
WEB-029 design pass on the signed-out screens: sign in, reset password, choose a new password, and the not-found and error pages. Presentation only; no auth behaviour, ports, handlers or strings changed.

## Screens
- Passed before this session: shell, home, chat, records, branding settings, onboarding, blueprint, staff console (#366 to #377), approval (#665), reports, department homes, document templates (#740).
- Passed now: login (platform and tenant look share the card), reset request, reset confirm, not found, error.
- Still open: staff pack publishing, inbox, sales (CRM), marketing, manufacturing, projects; payroll and email builder belong to rows running in parallel.

## Files touched
- `web/app/src/components/auth/`: card hierarchy (brand, h1, muted intro, large primary button, centred link with a touch-size target), status icons on alerts, the existing language switch under the card (shown on phones too), new `PlatformBrand` and design test.
- `web/app/src/components/login/BrandedLogin.tsx` and the three pages: the Seshna lockup heads the card on the untenanted host only.
- `web/app/src/components/Providers.tsx`: `useOptionalSettings` so the card still renders on the global error page.
- `web/app/src/app/global-error.tsx`: loads the fonts, mobile and foundation styles the card reads.

## Checks
- `pnpm lint`, `pnpm --dir app typecheck`, `npx vitest run` (1269 passed), `node --test scripts/*.test.*` (241 passed), `pnpm --dir app build`, `check-bundle-engine-gpl`.
- Screenshots (kept outside the repo) from the static export in headless Chrome: en and ar, light and dark, 1440 and 375, sign-in error and reset-sent states. No horizontal page overflow.
- Not checked: tenant look on screen, reset-confirm result states on screen, global error on screen, 768 and 1024, screen reader, Safari, Firefox.

## Review round 1 (Claude Opus 5.5, REQUEST_CHANGES)
- Fixed: lockup on the untenanted host only (`login/PlatformOnly.tsx`); tenant hosts keep the neutral fallback while branding loads or fails, and reset screens show no brand block (mounted tests). Title uses the h1 line-height and weight tokens. `LanguageSwitch` takes `always` in place of the order-dependent selector.
- Rerun: lint, typecheck, `npx vitest run` (1277 passed), `node --test` (241 passed), build, bundle check; screenshots of the tenant and untenanted hosts.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-029 stays `doing`: the open screens listed above. Reset screens on a tenant host show no brand block.
