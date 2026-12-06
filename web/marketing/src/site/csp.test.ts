import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { THEME_BOOT_SCRIPT } from './themeBoot';

// Q-97: the no-flash boot script is inline, so the CSP carries the SHA-256 of its exact text. If the script
// changes without the header changing, this fails.
const sha = (s: string) => `'sha256-${createHash('sha256').update(s, 'utf8').digest('base64')}'`;
const vercel = JSON.parse(readFileSync(resolve(__dirname, '../../vercel.json'), 'utf8'));
const header = (name: string): string | undefined =>
  (vercel.headers as Array<{ headers: Array<{ key: string; value: string }> }>)
    .flatMap((h) => h.headers)
    .find((h) => h.key.toLowerCase() === name.toLowerCase())?.value;

describe('marketing CSP, enforcing header', () => {
  const csp = header('Content-Security-Policy') ?? '';
  it('enforces the directives that cannot break hydration', () => {
    for (const d of ["frame-ancestors 'none'", "object-src 'none'", "base-uri 'self'", "form-action 'self'"]) expect(csp).toContain(d);
  });
  it('leaves script-src and default-src to the Report-Only header until they can be enforced', () => {
    expect(csp).not.toMatch(/script-src|default-src/);
  });
});

describe('marketing CSP (static export)', () => {
  const csp = header('Content-Security-Policy-Report-Only') ?? '';
  it('lists the hash of the exact boot script text', () => {
    expect(csp).toContain(sha(THEME_BOOT_SCRIPT));
  });
  it('fails if the script changes and the header does not', () => {
    expect(csp).not.toContain(sha(`${THEME_BOOT_SCRIPT} `));
  });
  it('allows no unsafe-inline or unsafe-eval for scripts and keeps object and frame sources closed', () => {
    const script = csp.split(';').map((d) => d.trim()).find((d) => d.startsWith('script-src')) ?? '';
    expect(script).not.toMatch(/unsafe-/);
    expect(csp).toMatch(/object-src 'none'/);
    expect(csp).toMatch(/frame-ancestors 'none'/);
    expect(csp).toMatch(/base-uri 'self'/);
  });
  it('the boot script only sets data-theme from a validated value', () => {
    expect(THEME_BOOT_SCRIPT).toContain("t==='light'||t==='dark'");
  });
});
