// Help centre search: pure, so the client filter and its test share it. Arabic is folded so a search matches
// with or without short vowels and across common letter variants (أ إ آ → ا, ى → ي, ة → ه, ؤ → و, ئ → ي).
import { stripRich } from './rich';

export function normalizeSearch(s: string): string {
  return stripRich(s)
    .toLowerCase()
    .normalize('NFKC')
    .replace(/[ً-ٰٟـ]/g, '')
    .replace(/[أإآٱ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه')
    .replace(/ؤ/g, 'و')
    .replace(/ئ/g, 'ي')
    .replace(/\s+/g, ' ')
    .trim();
}

/** True when every word of the query appears in the text (both normalised). An empty query matches everything. */
export function matchesQuery(text: string, query: string): boolean {
  const hay = normalizeSearch(text);
  return normalizeSearch(query).split(' ').filter(Boolean).every((w) => hay.includes(w));
}
