import { figureText } from '../../reports/format';
import type { Text } from './port';

/** The wording of the answer's own `{en, ar}` texts in the page's language. */
// The service's words may come from the visitor's own plan: signs that turn the direction of the rest of a line are dropped.
export const inLocale = (t: Text, locale: string): string => (locale === 'ar' ? t.ar || t.en : t.en || t.ar).replace(/[\u202a-\u202e\u2066-\u2069]/g, '');

/** An amount as the service sent it, grouped for reading. Formatting only: no number is made from it. */
export const amountText = (value: string, locale: string): string => figureText(value, locale, 'latn');
