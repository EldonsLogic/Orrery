import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const dir = join(dirname(fileURLToPath(import.meta.url)), '../messages');
export const locales = ['ar', 'en'];
export const defaultLocale = 'ar';
export const messages = Object.fromEntries(locales.map((l) => [l, JSON.parse(readFileSync(join(dir, `${l}.json`), 'utf8'))]));
export const directionOf = (l) => (l === 'ar' ? 'rtl' : 'ltr');
export const pickLocale = (v) => (locales.includes(v) ? v : defaultLocale);

/** Reads texts by key from one { ar, en } pair of message files; the storefront passes its own. */
export const translator = (texts) => (locale, key) => {
  let v = texts[locale];
  for (const part of key.split('.')) v = v?.[part];
  if (typeof v !== 'string') throw new Error(`missing message ${locale}:${key}`);
  return v;
};

/** t('ar', 'pay.title') */
export const t = translator(messages);
