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

  // A long value must wrap inside its column: a table that grows with it hides After and Kind above the sign buttons.
  it('keeps the wide table from growing with its content', () => {
    expect(css).toMatch(/@container \(width >= 36rem\) \{\s*\.table \{\s*table-layout: fixed;\s*\}/);
  });

  it('keeps Before ahead of After, on screen as in the page', () => {
    expect(css).not.toMatch(/(?<![-\w])order\s*:|-reverse|grid-area|grid-row|grid-column-start/);
    expect(narrow.match(/grid-column:[^;]*;/g)).toEqual(['grid-column: 1 / -1;', 'grid-column: 1 / -1;']);
  });

  // Without the container the phone and the wide layouts never start.
  it('measures the two layouts against the open draft', () => {
    expect(css).toMatch(/\n\.detail \{[^}]*container-type: inline-size;/);
  });
});
