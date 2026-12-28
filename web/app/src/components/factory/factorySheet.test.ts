import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(join(__dirname, 'Factory.module.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

describe('component requests sheet (WEB-029)', () => {
  it('has no shadow and no size or colour of its own', () => {
    expect(css).not.toContain('box-shadow');
    expect(css).not.toMatch(/font-size:(?!\s*var\()|line-height:(?!\s*var\()/);
    expect(css).not.toMatch(/\bcolor:(?!\s*var\()/);
  });

  // The open request is told by its edge too, for someone who does not see the tint.
  it('marks the open request with a thick start edge that does not move its words', () => {
    const open = css.match(/\.item\[aria-current='true'\] \{([^}]*)\}/)![1];
    expect(open).toContain('border-inline-start-width: var(--space-0_5);');
    expect(open).toContain('padding-inline-start: calc(var(--space-2) + var(--border-width) - var(--space-0_5));');
  });
});
