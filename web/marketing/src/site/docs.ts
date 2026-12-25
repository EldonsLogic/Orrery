// Copy of the company pages (about, partners, press) and the legal pages: content/resources/{company,legal}/<slug>.json.
// A section with "gap" names a fact or a decision that is still missing; it carries no text and the page leaves it out.
// The "sources" map beside the languages names the repository file each written section rests on. Server only.
import type { Locale } from '../i18n';
import { readResource } from './resources';

export interface DocSection {
  id: string; heading: string; body?: string[]; list?: string[];
  /** page: a page id on this site. */ links?: { page: string; label: string }[];
  /** file: a brand file served under /brand/. */ downloads?: { file: string; label: string }[];
  gap?: string;
}
export interface DocCopy {
  /** Legal pages only: the draft mark shown until the page is live. They carry no review date. */ draft?: string;
  metaTitle: string; metaDescription: string; h1: string; answer: string; reviewed?: string; sections: DocSection[];
}

export const COMPANY_SLUGS = ['about', 'partners', 'press'] as const;
export const companyCopy = (slug: string, l: Locale) => readResource<DocCopy>(`company/${slug}`)?.[l];
export const legalCopy = (slug: string, l: Locale) => readResource<DocCopy>(`legal/${slug}`)?.[l];
