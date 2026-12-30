import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

describe('marketing sheet (WEB-029)', () => {
  const css = readFileSync(join(__dirname, 'Marketing.module.css'), 'utf8');

  // The last column of the consent table (day and who recorded it) was cut off on a 1280 px screen.
  it('lets the consent tables wrap from tablet width', () => {
    expect(css).toMatch(/@media screen and \(width >= 48rem\) \{\s*table:has\(\.second\) th,\s*table:has\(\.second\) td \{[^}]*white-space: normal;/);
    // Without these two the last column is cut again, or a date breaks in two.
    expect(css).toMatch(/table:has\(\.second\) td \{[^}]*min-inline-size: 0;/);
    expect(css).toMatch(/table:has\(\.second\) time \{\s*white-space: nowrap;/);
  });

  it('keeps room between two channels, under a section title of the record, and the four tabs on one line of a phone', () => {
    expect(css).toMatch(/\.marks \{[^}]*flex-wrap: wrap;[^}]*gap: var\(--space-1\);/);
    expect(css).toMatch(/\.facts \{[^}]*auto-fill[^}]*margin-block: var\(--space-2\) 0;/);
    expect(css).toMatch(/@media screen and \(width < 37\.5rem\) \{\s*nav\.sections \{\s*column-gap: 0;/);
  });
});
