# web/marketing

Status: draft
Owner: unassigned

Purpose: public marketing website, Arabic-first, RTL, light/dark, using brand tokens. Content and structure: [docs/product/website.md](../../docs/product/website.md). Tokens: [docs/brand/tokens](../../docs/brand/tokens/tokens.json). Name and domain are placeholders until the name is cleared.

**Empty until gate G1.**

The AI assistant's name is written once, in `content/names.json`. In messages and content files write `{assistant}`; the loaders fill it in (`src/site/names.ts`), and `src/__tests__/assistant-name.test.ts` fails on a literal name anywhere else here (BRD-015). Identifiers that contain it in lower case or inside a longer word (the page slug and its content file, component and key names) are not covered and would need their own change in a rename.
