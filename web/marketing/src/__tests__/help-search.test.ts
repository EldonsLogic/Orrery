import { describe, expect, it } from 'vitest';
import { matchesQuery, normalizeSearch } from '../site/help-search';
import { helpCopy } from '../site/resources';

describe('help centre search', () => {
  it('folds Arabic short vowels and letter variants', () => {
    expect(normalizeSearch('أَفعّل الوضعَ الداكن')).toBe('افعل الوضع الداكن');
    expect(matchesQuery('كيف أفعّل الوضع الداكن؟', 'افعل الداكن')).toBe(true);
    expect(matchesQuery('مركز المساعدة', 'مساعده')).toBe(true);
    // Arabic-Indic digits are kept, not stripped with the vowel marks.
    expect(normalizeSearch('١٠ موظفين')).toBe('١٠ موظفين');
    expect(matchesQuery('مركز المساعدة', '١٠')).toBe(false);
  });

  it('matches every word, ignores case and markup, and treats an empty query as a match', () => {
    expect(matchesQuery('What is <bdi>Seshna</bdi>?', 'seshna what')).toBe(true);
    expect(matchesQuery('Dark mode', 'dark payroll')).toBe(false);
    expect(matchesQuery('anything', '  ')).toBe(true);
  });

  it('finds the dark mode answer in both languages', () => {
    for (const [l, q] of [['en', 'dark mode'], ['ar', 'الوضع الداكن']] as const) {
      const hits = helpCopy(l)!.topics.flatMap((t) => t.articles).filter((a) => matchesQuery(`${a.q} ${a.a}`, q));
      expect(hits.length, l).toBeGreaterThan(0);
    }
  });
});
