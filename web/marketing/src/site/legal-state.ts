// Which legal pages are live. The rule is in scripts/legal-gate.mjs; next.config.mjs runs it at build time and passes the
// result in LIVE_LEGAL, so neither the drafts nor the publishing data reach the browser. Unset means none is live.
export const LEGAL_SLUGS = ['terms', 'privacy', 'cookies', 'dpa', 'sub-processors', 'acceptable-use'] as const;
export type LegalSlug = (typeof LEGAL_SLUGS)[number];

export const liveLegalSlugs = (): LegalSlug[] => {
  const live = (process.env.LIVE_LEGAL ?? '').split(',');
  return LEGAL_SLUGS.filter((s) => live.includes(s));
};
