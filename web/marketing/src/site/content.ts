// Page copy for module and product pages: content/pages/<slug>.json, one file per page with an en and an ar block.
// Read at build time (server only). The copy is final-draft wording: components render it, they never rewrite it.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import type { Locale } from '../i18n';
import { parseNamed } from './names';

export interface Row { label: string; value: string }
export const COUNTRY_CODES = ['SA', 'AE', 'EG', 'QA'] as const;
export type CountryCode = (typeof COUNTRY_CODES)[number];
/** Country code to page slug (pages.ts uses English slugs). */
export const COUNTRY_SLUG: Record<CountryCode, string> = {
  SA: 'saudi-arabia', AE: 'united-arab-emirates', EG: 'egypt', QA: 'qatar',
};

export interface ModuleCopy {
  metaTitle: string; metaDescription: string; eyebrow: string; h1: string; answer: string;
  seshDemo: { request: string; reply: string; draft: Row[]; approves: string };
  threeSteps: { aiDrafts: string; codeComputes: string; personApproves: string };
  countries: Record<CountryCode, string>;
  worksWith: string[];
  sampleOutput: { title: string; rows: Row[] };
  controls: string[];
  faq: { q: string; a: string }[];
  features: IconItem[];
  connects: { title: string; steps: string[] };
}
export interface IconItem { icon: string; title: string; body: string }
export interface ProductCopy {
  metaTitle: string; metaDescription: string; h1: string; answer: string;
  sections: { heading: string; body: string }[];
  /** Platform page only: the 19 modules in four groups. */
  showcase?: { group: string; title: string; modules: { slug: string; headline: string }[] }[];
}
export interface SolutionCopy {
  metaTitle: string; metaDescription: string; eyebrow: string; h1: string; answer: string;
  blueprint: { intro: string; modules: { slug: string; why: string }[] };
  alsoUses: string[];
  monthInLife: { title: string; body: string }[];
  sectorRules: string[];
  beforeGoLive: string[];
  example: { title: string; rows: Row[] };
  faq: { q: string; a: string }[];
}
export interface CountryCopy {
  metaTitle: string; metaDescription: string; eyebrow: string; h1: string; answer: string;
  taxes: { name: string; localName?: string; what: string }[];
  obligations: { item: string; authority: string; date?: string; sourceUrl: string; verifiedOn: string }[];
  covers: { module: string; text: string }[];
  youDo: string[];
  setup: { title: string; body: string }[];
  goLive: string[];
  faq: { q: string; a: string }[];
  runHere: { title: string; items: IconItem[] };
}
export interface PageFile<T> { slug: string; en: T; ar: T }

// The build runs in web/marketing, the workspace test runner in web/, and a dev server may start from the repo root.
export const CONTENT_DIR = ['content', 'marketing/content', 'web/marketing/content'].map((d) => path.join(process.cwd(), d, 'pages'))
  .find((d) => existsSync(d)) ?? path.join(process.cwd(), 'content', 'pages');
export const PRODUCT_SLUGS = ['platform', 'how-it-works', 'sesh'] as const;

const cache = new Map<string, PageFile<unknown>>();
export function readPageFile<T>(slug: string): PageFile<T> | undefined {
  if (!cache.has(slug)) {
    try {
      cache.set(slug, parseNamed<PageFile<unknown>>(readFileSync(path.join(CONTENT_DIR, `${slug}.json`), 'utf8')));
    } catch {
      return undefined;
    }
  }
  return cache.get(slug) as PageFile<T>;
}

/** The copy file (without .json) behind a page path. Slugs can collide (modules/manufacturing and solutions/manufacturing),
 *  so pages are resolved by path, never by bare slug. */
export function copyFileFor(pagePath: string): string | undefined {
  const slug = pagePath.split('/').pop() ?? pagePath;
  if (pagePath.startsWith('modules/') || (PRODUCT_SLUGS as readonly string[]).includes(pagePath) || pagePath === 'accountants') return slug;
  if (pagePath === 'solutions/manufacturing') return 'solution-manufacturing';
  if (pagePath.startsWith('solutions/')) return slug;
  if (pagePath.startsWith('countries/')) return `country-${slug}`;
  return undefined;
}

export const getCopy = <T>(pagePath: string, locale: Locale): T | undefined => {
  const file = copyFileFor(pagePath);
  return file ? readPageFile<T>(file)?.[locale] : undefined;
};
export const contentSlugs = () => readdirSync(CONTENT_DIR).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5));
