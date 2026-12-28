import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const read = (file: string) => readFileSync(join(__dirname, file), 'utf8');
const css = read('Factory.module.css').replace(/\/\*[\s\S]*?\*\//g, '');

describe('component requests sheet (WEB-029)', () => {
  it('has no shadow and no size or colour of its own', () => {
    expect(css).not.toContain('box-shadow');
    expect(css).not.toMatch(/font-size:(?!\s*var\()|line-height:(?!\s*var\()/);
    expect(css).not.toMatch(/\bcolor:(?!\s*var\()/);
  });

  // The open request is told by its edge too, for someone who does not see the tint.
  it('marks the open request with a thick start edge', () => {
    expect(css).toMatch(/\.item\[aria-current='true'\] \{[^}]*border-inline-start-width: var\(--space-0_5\)/);
  });

  // Broken off names in five narrow columns were the phone's old table; the shared one scrolls and is a tab stop.
  it('draws the draft fields with the shared table', () => {
    const detail = read('RequestDetail.tsx');
    expect(detail).toContain('<Table');
    expect(detail).not.toContain('<table');
  });
});
