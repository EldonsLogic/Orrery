// Page copy for module and product pages: content/pages/<slug>.json, one file per page with an en and an ar block.
// Read at build time (server only). The copy is final-draft wording: components render it, they never rewrite it.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import type { Locale } from '../i18n';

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
}
export interface ProductCopy {
  metaTitle: string; metaDescription: string; h1: string; answer: string;
  sections: { heading: string; body: string }[];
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
      cache.set(slug, JSON.parse(readFileSync(path.join(CONTENT_DIR, `${slug}.json`), 'utf8')) as PageFile<unknown>);
    } catch {
      return undefined;
    }
  }
  return cache.get(slug) as PageFile<T>;
}

export const getCopy = <T extends ModuleCopy | ProductCopy>(slug: string, locale: Locale): T | undefined => readPageFile<T>(slug)?.[locale];
export const contentSlugs = () => readdirSync(CONTENT_DIR).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5));
