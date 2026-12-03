# Session log: web-039-home-story

Date: 2026-11-29
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-039

## Summary
Gave the home page a clear story: chapter labels (01 The problem, 02 Set up, 03 Run, 04 Modules, 05 Control) replace the 'composing/ready' pills, a slim sticky chapter bar under the header, one-line bridges between sections, and leads where a section lacked one; the sticky product screen now stops below the bar.

## Files touched
- web/marketing/src/components/home/Chapters.tsx (new), Gen.tsx, Problem.tsx, ScreenShowcase.tsx, Platform.tsx, Trust.tsx, Home.tsx
- web/marketing/content/home/{en,ar}.json: chapter block
- web/marketing/src/styles/home-base.css, home-sections.css, home-screens.css; src/__tests__/home.test.ts

- web/marketing/src/components/site/BackToTop.tsx, src/styles/site-top.css, layout.tsx, messages common.backToTop: site-wide back-to-top button

## Decisions
- Eldon, 2026-11-29: the home lacked a clear story; approved building it and merging without the partner review.
- The partner's design, animations and copy are kept; only the pill words were replaced. Arabic additions need a native read.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Flag the story changes to the partner so Website/ stays in sync; WEB-042 remaining pages.
