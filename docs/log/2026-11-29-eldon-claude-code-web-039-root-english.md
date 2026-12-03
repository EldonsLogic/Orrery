# Session log: web-039-root-english

Date: 2026-11-29
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-039

## Summary
The marketing site's bare address now opens the English site (/en/) instead of Arabic, at Eldon's request; the root redirect page is noindex too.

## Files touched
- web/marketing/public/index.html: redirect to /en/, noindex
- web/marketing/src/i18n.ts: defaultLocale en

## Decisions
- Eldon, 2026-11-29: English is the default for the marketing site; approved merging without the partner review.

## Tokens or cost
Unknown or approximate, if known.

## Next step
WEB-042 remaining pages; WEB-044 indexing at domain launch.
