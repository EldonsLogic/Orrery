# Brand font glyph check (BRD-011)

Checked 2026-12-04 with fontTools (`uv run --no-project --with fonttools --with brotli python3 -I`, cmap, hmtx, GSUB and fvar read directly). Files checked: `web/app/public/fonts/Cairo-subset.woff2` and `ReadexPro-subset.woff2` as shipped in PR #320 branch `web-028-self-host-fonts` (not yet on main; PR #366 carries the same two files unchanged). No font was downloaded. This is an independent re-run of the glyph rows in #320's `docs/brand/font-licence-check.md`; it adds nothing that contradicts them. Licences, provenance and hashes stay in #320 and `font-provenance.md`; this file does not repeat them.

| Check | Cairo (subset) | Readex Pro (subset) |
|---|---|---|
| Arabic-Indic digits U+0660 to U+0669 | 10 of 10 | 10 of 10 |
| Extended Arabic-Indic digits U+06F0 to U+06F9 | 10 of 10 | 0 of 10 |
| `tnum` feature in GSUB | absent | absent |
| Western digits 0 to 9, advance widths | all 559 (tabular by default) | 500 to 620, 10 distinct (proportional) |
| Arabic-Indic digit widths | 257 to 686, proportional | 281 to 630, proportional |
| U+20C3 | absent | absent |
| U+20C1 (named SAUDI RIYAL SIGN in Unicode 17.0 data) | absent | absent |
| Variable axes kept | wght 500 to 600 | wght 400 to 500 |

## Findings

1. `font-variant-numeric: tabular-nums` has no effect in either font (no `tnum`). Cairo's Western digits align anyway; Readex Pro's do not. This is why #320 sets numbers in Cairo.
2. Extended digits (Persian and Urdu style) are missing from Readex Pro. Only matters if a market asks for them.
3. Neither font has the Saudi riyal sign. The product must use "SAR" or the Arabic abbreviation until a font with the glyph is licensed and bundled.
4. Code point correction: repo docs write the riyal sign as U+20C3. Python 3 `unicodedata` (Unicode 17.0.0) names U+20C1 as SAUDI RIYAL SIGN and has no name for U+20C3. unicode.org was not fetched, so treat this as strong but UNVERIFIED against the standard. `docs/brand/font-licence-check.md` and `10-open-items.md` should say U+20C1 once checked; left for the owner of those files because #320 edits them.
5. Not checked: visual shaping quality, Arial, Noto Sans Arabic, DejaVu Sans (not in the repo as files).

## Reproduce

Extract the two woff2 files from the PR branch, then read `TTFont(path).getBestCmap()`, `['hmtx']`, `['GSUB'].table.FeatureList` and `['fvar']`.
