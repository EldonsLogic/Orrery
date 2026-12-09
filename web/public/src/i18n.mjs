import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const dir = join(dirname(fileURLToPath(import.meta.url)), '../messages');
export const locales = ['ar', 'en'];
export const defaultLocale = 'ar';
export const messages = Object.fromEntries(locales.map((l) => [l, JSON.parse(readFileSync(join(dir, `${l}.json`), 'utf8'))]));
export const directionOf = (l) => (l === 'ar' ? 'rtl' : 'ltr');
export const pickLocale = (v) => (locales.includes(v) ? v : defaultLocale);

/** t('ar', 'pay.title') */
export function t(locale, key) {
  let v = messages[locale];
  for (const part of key.split('.')) v = v?.[part];
  if (typeof v !== 'string') throw new Error(`missing message ${locale}:${key}`);
  return v;
}
