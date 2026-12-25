import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

describe('payroll sheet (WEB-029)', () => {
  const css = readFileSync(join(__dirname, 'Payroll.module.css'), 'utf8');
  const rule = (start: RegExp) => css.match(start)?.[0] ?? '';

  // In a grid of equal columns a long total ran out of its card and was cut, above the approval buttons.
  it('never makes a total card narrower than its total', () => {
    expect(rule(/\n\.stats \{[^}]*\}/)).toContain('flex-wrap: wrap;');
    expect(rule(/\n\.stats \{[^}]*\}/)).not.toContain('grid');
    expect(css).not.toMatch(/\.stat(Value|s)? [^{]*\{[^}]*(overflow: hidden|min-inline-size: 0|text-overflow)/);
  });

  it('breaks a name or a typed reason without spaces inside its place, and leaves amounts whole', () => {
    const breaking = [...css.matchAll(/([^{}]*)\{[^}]*overflow-wrap: anywhere;[^}]*\}/g)].map((m) => m[1]!.replace(/\/\*[\s\S]*?\*\//g, '').trim().split(/,\s*/));
    expect(breaking).toEqual([['.page tbody th', '.person', '.issue > span', '.confirm', '.facts dd']]);
  });
});
