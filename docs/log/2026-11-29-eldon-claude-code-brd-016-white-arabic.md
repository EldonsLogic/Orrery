# Session log: brd-016-white-arabic

Date: 2026-11-29
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BRD-016,WEB-039

## Summary
Set one Arabic standard for Seshna (clear neutral MSA, 'white Arabic', docs/brand/13-arabic-style.md with a dialect table and glossary) and rewrote all marketing-site Arabic to it: home, menus, footer, 19 module pages, product, solution and country pages. Also stopped Seshna/Sesh appearing in capitals in uppercase labels.

## Files touched
- docs/brand/13-arabic-style.md (new), docs/brand/06-voice-tone.md: the Arabic rule
- web/marketing/content/home/ar.json, messages/ar.json, content/pages/*.json (ar blocks)
- web/marketing/content/pages/retail.json: FAQ aligned to the POS-connector model (en and ar)
- web/marketing/src/styles/site-base.css, site-module.css, home-sections.css: sentence case for labels that carry the brand name

## Decisions
- Eldon, 2026-11-29: site Arabic mixed Saudi and Egyptian registers; use one clear neutral Arabic. WhatsApp as واتساب, supplier as مورد, Mudad as مدد, tanween fath unmarked.
- Delegated: three Opus subagents rewrote the Arabic; consistency pass and checks by Opus. A native speaker reviews before launch.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Native Arabic review before launch; tell the partner about the Arabic standard so Website/ follows it.
