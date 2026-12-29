import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(join(__dirname, 'UpdatesView.module.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const rule = (selector: string) => css.split('}').find((part) => part.split('{')[0]!.trim() === selector)?.split('{')[1] ?? '';

describe('notification list sheet (WEB-029)', () => {
  it('sets its title like the other titles of Home', () => {
    expect(rule('.title')).toContain('font-family: var(--font-heading);');
  });

  it('gives Arabic the line heights of Arabic', () => {
    expect(rule(':lang(ar) .title')).toContain('line-height: var(--text-h3-line-ar);');
    expect(rule(':lang(ar) .muted')).toContain('line-height: var(--text-small-line-ar);');
  });

  // The badge fell under a title of two lines on a phone.
  it('keeps the badge beside the title', () => {
    expect(rule('.head')).toContain('flex-wrap: nowrap;');
    expect(rule('.head > :first-child')).toContain('min-inline-size: 0;');
    expect(rule('.head > :last-child')).toContain('flex: none;');
  });
});
