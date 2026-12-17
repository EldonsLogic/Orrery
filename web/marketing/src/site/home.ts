// Home page copy and the shapes it uses. The copy is content/home/{en,ar}.json (moved from the partner's site, WEB-039);
// structure (which modules sit in which group, in which order) lives here so the JSON stays text only.
import ar from '../../content/home/ar.json';
import en from '../../content/home/en.json';
import type { Locale } from '../i18n';
import { named } from './names';

export type Block =
  | { k: 'kpis'; items: { label: string; value: string; unit?: string }[] }
  | { k: 'table'; cols: string[]; rows: string[][] }
  | { k: 'flow'; steps: string[]; active: number }
  | { k: 'levels'; items: { label: string; value: number; max: number; note?: string; low?: boolean }[] }
  | { k: 'bars'; caption: string; labels: string[]; values: number[] }
  | { k: 'chat'; turns: { ai?: boolean; text: string }[] }
  | { k: 'checks'; items: { text: string; state: 'done' | 'review' | 'todo' }[] }
  | { k: 'fields'; items: { label: string; value: string | { date: 'gregory' | 'islamic-umalqura' } }[] }
  | { k: 'diff'; label: string; before: string; after: string }
  | { k: 'doc' };

export type Scene = {
  label: string; prompt: string; description: string; title: string;
  /** Sidebar entry shown as current in the recreated app screen (a key of `chrome.nav`). */
  active: string;
  /** Index of the block that gets the highlight and the phone zoom. */
  highlight: number;
  blocks: Block[];
};

export type HomeCopy = Record<string, unknown> & {
  visuals: Record<string, { prompt: string; blocks: Block[] }>;
  chrome: { nav: Record<string, string>; search: string; company: string };
  screens: { setup: Record<string, Scene>; daily: Record<string, Scene> };
};

const COPY = { ar: named(ar), en: named(en) };
export const homeCopy = (locale: Locale): HomeCopy => COPY[locale] as unknown as HomeCopy;

/** Module pages shown as links in the capabilities grid (slugs under `modules/`). */
export const CAPABILITY_MODULES = ['accounting', 'banking', 'tax', 'e-invoicing', 'sales', 'purchasing', 'inventory', 'hr', 'payroll', 'crm', 'projects', 'reports'] as const;
export const FAQ_IDS = ['setup', 'language', 'control', 'data', 'countries', 'start', 'ask'] as const;
/** Questions whose answer ends with the public email address. */
export const FAQ_EMAIL_IDS: readonly string[] = ['data', 'countries', 'ask'];
export const TRUST_IDS = ['review', 'permissions', 'language'] as const;
export const SETUP_SCENES = ['talk', 'blueprint', 'flows', 'approve'] as const;
export const DAILY_SCENES = ['overview', 'answer', 'approval', 'change'] as const;
export const NAV_ORDER = ['home', 'ask', 'blueprint', 'approvals', 'sales', 'stock', 'accounts'] as const;

/** Dotted-path lookup into the copy; a missing key throws, so the page cannot ship without its text. */
export function lookup(copy: HomeCopy, key: string): string {
  let node: unknown = copy;
  for (const part of key.split('.')) node = (node as Record<string, unknown> | undefined)?.[part];
  if (typeof node !== 'string') throw new Error(`home copy: missing key ${key}`);
  return node;
}
