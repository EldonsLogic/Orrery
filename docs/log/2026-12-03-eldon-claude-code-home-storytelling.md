# Session log: home-storytelling

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-045

## Summary
Home page storytelling pass and the inner-page section headlines (WEB-045): the chapter headlines from #433 now carry the story, and each section's body copy was cut to one or two confident sentences that support its headline. Hedged wording ("can", "should") and on-page meta notes were removed. The hero eyebrow now reads "The AI-native business operating system for the Middle East". Arabic was written from the meaning, in neutral MSA per docs/brand/13-arabic-style.md, not translated line by line.

## Files touched
- web/marketing/content/home/en.json: hero eyebrow and description, problem, shift, setup, daily, platform, trust and cta body copy.
- web/marketing/content/home/ar.json: the same keys, written in Arabic from meaning.
- docs/PLAN.md: WEB-045 added (eldon, doing).
- web/marketing/messages/en.json and ar.json (pageKit): part 2. The shared section headings on all module, solution, role and country pages now read as story headlines (for example "AI prepares. You decide", "Built for your country's rules", "You stay in control", "Tested before you go live"). Arabic "computes" label fixed to the glossary term (الكود يحسب).

## Decisions
- Eldon, 2026-12-03: dropped the claim that the AI never accesses client data after a repo check showed it is not true as designed; it appears nowhere on the site.
- Eldon, 2026-12-02: "do the needful" on the storytelling proposal (headline-first story on home, then module, solution and country pages). Eldon, 2026-12-03: "Yes, start it".

## Tokens or cost
Unknown.

## Next step
WEB-045 can close after review. A native copywriter reads the Arabic before launch (BRD-016).
