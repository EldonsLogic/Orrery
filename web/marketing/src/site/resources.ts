// Copy for compare pages, guides, the glossary, /facts and the trust centre: content/resources/**.json, one file per
// page (glossary: one file for all terms) with an en and an ar block. Read at build time (server only). Kept apart from
// content/pages so the module, solution and country tests are not affected.
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import type { Locale } from '../i18n';
import type { Row, IconItem } from './content';
import { parseNamed } from './names';

export interface Source { label: string; url: string; accessed: string }
export interface Faq { q: string; a: string }

/** One comparison row. `source` is the page we read for the other side; a row without one is a method row (our view). */
export interface CompareRow { label: string; seshna: string; other: string; source?: Source }
export interface CompareCopy {
  /** The other side's name as written in the page (a vendor name or a method). */ name: string;
  metaTitle: string; metaDescription: string; h1: string; answer: string;
  /** What the table below is based on and when we last read it. */
  basis: string; reviewed: string;
  whoFor: string;
  rows: CompareRow[];
  pricing: string;
  fitSeshna: string[]; fitOther: string[];
  moving: string[];
  faq: Faq[];
}
export interface GuideCopy {
  metaTitle: string; metaDescription: string; h1: string; answer: string; reviewed: string;
  sections: { id: string; heading: string; body: string; steps?: string[] }[];
  example: { title: string; intro: string; rows: Row[]; note: string };
  countryNotes: { country: string; text: string }[];
  sources: Source[];
  faq: Faq[];
  related: string[];
}
export interface TermCopy {
  term: string; /** The same term in the other language. */ alt: string;
  definition: string; why: string; rule: string; example: string;
  countries?: string; appears: string[]; source: Source;
}
export interface FactsCopy {
  metaTitle: string; metaDescription: string; h1: string; answer: string; reviewed: string;
  groups: { title: string; rows: { label: string; value: string; source?: Source }[] }[];
  notYet: { title: string; items: string[] };
}
export interface TrustCopy {
  metaTitle: string; metaDescription: string; h1: string; answer: string; reviewed: string;
  status: { title: string; body: string };
  controls: { title: string; items: (IconItem & { state: 'designed' | 'building' | 'later' })[] };
  stateLabels: Record<'designed' | 'building' | 'later', string>;
  aiRules: { title: string; items: string[] };
  notClaimed: { title: string; items: string[] };
  report: { title: string; body: string };
  faq: Faq[];
}
export interface HelpCopy {
  metaTitle: string; metaDescription: string; h1: string; answer: string; reviewed: string;
  /** link: a page id the answer points to (rendered as a link under the answer). */
  topics: { id: string; title: string; articles: (Faq & { link?: string })[] }[];
  contact: { title: string; body: string };
}
export interface Pair<T> { en: T; ar: T }

export const RESOURCE_DIR = ['content', 'marketing/content', 'web/marketing/content'].map((d) => path.join(process.cwd(), d, 'resources'))
  .find((d) => existsSync(d)) ?? path.join(process.cwd(), 'content', 'resources');

import { VENDOR_SLUGS, METHOD_SLUGS, GUIDE_SLUGS, TERM_SLUGS } from './resource-slugs';
export { VENDOR_SLUGS, METHOD_SLUGS, GUIDE_SLUGS, TERM_SLUGS };

const cache = new Map<string, unknown>();
export function readResource<T>(rel: string): Pair<T> | undefined {
  if (!cache.has(rel)) {
    try {
      cache.set(rel, parseNamed(readFileSync(path.join(RESOURCE_DIR, `${rel}.json`), 'utf8')));
    } catch {
      return undefined;
    }
  }
  return cache.get(rel) as Pair<T>;
}
export const compareCopy = (slug: string, l: Locale) => readResource<CompareCopy>(`compare/${slug}`)?.[l];
export const guideCopy = (slug: string, l: Locale) => readResource<GuideCopy>(`guides/${slug}`)?.[l];
export const factsCopy = (l: Locale) => readResource<FactsCopy>('facts')?.[l];
export const trustCopy = (l: Locale) => readResource<TrustCopy>('trust')?.[l];
export const helpCopy = (l: Locale) => readResource<HelpCopy>('help')?.[l];
/** Newest review date among a hub's pages (so a hub hero never shows a stale hard-coded date). */
const newest = (dates: (string | undefined)[]) => dates.filter((d): d is string => !!d).sort().at(-1) ?? '';
export const compareReviewed = (l: Locale) => newest([...VENDOR_SLUGS, ...METHOD_SLUGS].map((s) => compareCopy(s, l)?.reviewed));
export const guidesReviewed = (l: Locale) => newest(GUIDE_SLUGS.map((s) => guideCopy(s, l)?.reviewed));
export const glossaryReviewed = (l: Locale) => newest(TERM_SLUGS.map((s) => termCopy(s, l)?.source?.accessed));

export const termCopy = (slug: string, l: Locale): TermCopy | undefined =>
  readResource<Record<string, TermCopy>>('glossary')?.[l]?.[slug];
