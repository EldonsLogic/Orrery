import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { firstPaintScript } from '../lib/firstPaint';

// WEB-053: the app's enforced CSP. The first-paint script is inline in <head>, so script-src carries the SHA-256 of
// its exact text; every other inline script is moved to a same-origin file at build and
// web/scripts/check-export-csp.mjs fails the build on any unhashed one.
const sha = (s: string) => `'sha256-${createHash('sha256').update(s, 'utf8').digest('base64')}'`;
type Rule = { source: string; headers: Array<{ key: string; value: string }> };
const vercel = JSON.parse(readFileSync(resolve(__dirname, '../../vercel.json'), 'utf8')) as { headers: Rule[] };
const cspRules = vercel.headers.filter((r) => r.headers.some((h) => h.key.toLowerCase() === 'content-security-policy'));
const policyFor = (path: string) => {
  const hits = cspRules.filter((r) => new RegExp(`^${r.source.replace(/:[A-Za-z_]\w*(?=\()/g, '')}$`).test(path));
  expect(hits).toHaveLength(1); // disjoint sources: Vercel precedence never decides which policy applies
  return hits[0].headers.find((h) => h.key.toLowerCase() === 'content-security-policy')!.value;
};
const directive = (csp: string, name: string) =>
  csp.split(';').map((d) => d.trim()).find((d) => d.startsWith(`${name} `)) ?? '';

describe('app CSP', () => {
  const app = policyFor('/login/');
  const docs = policyFor('/design-system/index.html');

  it('lists the hash of the exact first-paint script and fails if it changes', () => {
    expect(directive(app, 'script-src')).toContain(sha(firstPaintScript()));
    expect(app).not.toContain(sha(`${firstPaintScript()} `));
  });
  it('allows no unsafe script sources on any route', () => {
    for (const csp of [app, docs]) {
      expect(directive(csp, 'script-src')).toBe(`script-src 'self' ${sha(firstPaintScript())}`);
      expect(csp).toMatch(/(^|; )default-src 'self'(;|$)/);
      for (const d of ["object-src 'none'", "base-uri 'self'", "frame-ancestors 'none'", "form-action 'self'"]) expect(csp).toContain(d);
    }
  });
  it('connects only to its own origin until the gateway origin is wired (AG-UI port, Q-270)', () => {
    expect(directive(app, 'connect-src')).toBe("connect-src 'self'");
  });
  it('only the generated design-system pages may load Google Fonts', () => {
    expect(app).not.toMatch(/fonts\.(googleapis|gstatic)\.com/);
    expect(directive(docs, 'style-src')).toContain('https://fonts.googleapis.com');
    expect(directive(docs, 'font-src')).toContain('https://fonts.gstatic.com');
  });
  it('every route gets a CSP, and the app stays out of search indexes', () => {
    for (const p of ['/', '/chat/', '/design-system/', '/design-system', '/design-system/index.html', '/404.html']) policyFor(p);
    expect(policyFor('/design-system')).toBe(docs);
    expect(policyFor('/login/')).toBe(app);
    const robots = vercel.headers.flatMap((r) => r.headers).find((h) => h.key === 'X-Robots-Tag');
    expect(robots?.value).toBe('noindex, nofollow');
  });
});
