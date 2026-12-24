// WEB-062: the one list of pages the online judge demo serves.
import { describe, expect, it } from 'vitest';
import { existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { DEMO_GROUPS, DEMO_PAGES, demoPageOf } from './demoPages';

const APP = join(__dirname, '../app');
const hasPage = (dir: string): boolean =>
  existsSync(dir) && readdirSync(dir, { withFileTypes: true }).some((e) => (e.isDirectory() ? hasPage(join(dir, e.name)) : e.name === 'page.tsx'));

describe('demo page list', () => {
  it('has a built page for every ready entry', () => {
    for (const p of DEMO_PAGES.filter((x) => x.ready)) {
      expect(['(app)', '(staff)', '.'].some((g) => hasPage(join(APP, g, p.path))), p.path).toBe(true);
    }
  });
  it('names each path once, in a known group, and leaves the sign-in and design pages out', () => {
    const paths = DEMO_PAGES.map((p) => p.path);
    expect(new Set(paths).size).toBe(paths.length);
    for (const p of DEMO_PAGES) expect([...DEMO_GROUPS, null]).toContain(p.group);
    expect(DEMO_PAGES.filter((p) => p.group === null).map((p) => p.path)).toEqual(['demo']);
    for (const out of ['login', 'reset-password', 'preview', 'design-system', 'approval/blocked']) expect(paths).not.toContain(out);
    expect(DEMO_PAGES.filter((p) => !p.ready)).toEqual([]);
  });
  it('finds the entry of an address by whole segments', () => {
    expect(demoPageOf('/records/customer/CUST-001/')?.path).toBe('records');
    expect(demoPageOf('/settings/branding/')?.path).toBe('settings/branding');
    expect(demoPageOf('/approval/')?.group).toBe('plan');
    expect(demoPageOf('/approvals/')?.group).toBe('practice');
    // the closest entry, whatever the order of the list
    expect(demoPageOf('/marketing/email/launch/')?.path).toBe('marketing/email');
    expect(demoPageOf('/marketing/emails/')?.path).toBe('marketing');
    expect(demoPageOf('/console/packs/')?.path).toBe('console/packs');
    expect(demoPageOf('/console/')?.group).toBe('team');
    expect(demoPageOf('/login/')).toBeUndefined();
    expect(demoPageOf('/')).toBeUndefined();
  });
});
