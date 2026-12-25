import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

describe('pack publishing sheet (WEB-029)', () => {
  const css = readFileSync(join(__dirname, 'PackPublish.module.css'), 'utf8');
  const from = css.indexOf('@container (width < 36rem)');
  const narrow = css.slice(from, css.indexOf('\n}\n', from));

  it('has no shadow', () => {
    expect(css).not.toContain('box-shadow');
  });

  // Before and After must stay under their own headers once a narrow screen stacks the rows.
  it('gives the header row and the value rows one column template', () => {
    expect(narrow).toMatch(/\.table tr \{\s*display: grid;\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/);
    expect(narrow.match(/grid-template-columns/g)).toHaveLength(1);
  });

  // Only the two headers that are clipped from view leave the grid; a hidden header must stay readable aloud.
  it('keeps the clipped headers in the reading order', () => {
    expect(narrow).toMatch(/thead th:first-child,\s*\.table thead th:last-child \{\s*position: absolute;/);
    expect(narrow).not.toMatch(/display: none|visibility: hidden/);
  });
});
