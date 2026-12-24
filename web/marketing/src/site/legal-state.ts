// The publishing switch of the legal pages (WEB-042). content/legal-state.json is the page data: each legal page is a
// draft until a lawyer has checked it, and stays off the site until a founder switches it on. A page is live only when
// both say so: "status" set to "checked by a lawyer" and "published" set to true. Plain data, safe for client code.
import state from '../../content/legal-state.json';

export const LEGAL_SLUGS = ['terms', 'privacy', 'cookies', 'dpa', 'sub-processors', 'acceptable-use'] as const;
export type LegalSlug = (typeof LEGAL_SLUGS)[number];
export const DRAFT = 'draft, not checked by a lawyer';
export const CHECKED = 'checked by a lawyer';
export interface LegalEntry { status: string; published: boolean }

export const isLive = (e: LegalEntry | undefined): boolean => e?.published === true && e.status === CHECKED;
export const liveLegalSlugs = (): LegalSlug[] => LEGAL_SLUGS.filter((s) => isLive((state as Record<string, LegalEntry>)[s]));
