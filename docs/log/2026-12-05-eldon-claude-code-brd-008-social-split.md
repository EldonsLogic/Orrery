# Session log: brd-008-social-split

Date: 2026-12-05
Author: eldon
Tool and model: claude-code, Claude Sonnet 5.5
Plan IDs: BRD-008, BRD-009

## Summary
Removed `build_social.py` and the social PNGs from this PR on the partner's 2026-12-05 decision; they moved to a draft PR held until LEG-008 (branch brd-009-social-images-hold). This PR keeps the favicon generator (BRD-008). The earlier log of this PR still lists the social work; it is append-only, so this log supersedes that part.

## Files touched
- Removed: docs/brand/tools/build_social.py, docs/brand/logo/social/*.png

## Decisions
- None new; the partner's posted decision is applied.

## Tokens or cost
Unknown.

## Next step
BRD-008 remainder as in the earlier log, minus the social images.

## Review fixes (2026-12-05)
Geometry budget in the favicon builder (finite, bound 10000, 20000 points; unreadable marks fall back to the monogram), `label_low_contrast` warning when neither label colour reaches 4.5:1, first character only for the monogram letter (and `?` when the font has no glyph), all five warning codes in `favicon.ts` with message keys, README tool listing. Follow-up, outside this PR's files: the EN and AR catalogue entries under `branding.favicon.warning.*` in `web/app/messages/`.
