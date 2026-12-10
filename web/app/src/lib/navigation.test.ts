import { describe, expect, it } from 'vitest';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { buildNav, isCurrent, screenLinks } from './navigation';
import { fixtureHomes } from '../departments/fixture';
import { fixtureDefinitions } from '../reports/fixture';
import { callerOf, fixtureSession, placeholderSwitchWorkspace } from './session';
import { fixtureData } from '../records/fixture/rows';

const ids = (roles: string[], locale = 'en') =>
  buildNav(fixtureData, { roleIds: roles }, locale, { home: 'Home' }).flatMap((s) => s.items.map((i) => i.id));

describe('buildNav', () => {
  it('always offers home and lists only entities the roles may list', () => {
    expect(ids(['owner'])).toContain('home');
    expect(ids(['owner'])).toContain('sales_order');
    expect(ids(['nobody'])).toEqual(['home']); // deny by default
    expect(ids([])).toEqual(['home']);
  });
  it('labels in the locale and links to the record routes', () => {
    const nav = buildNav(fixtureData, { roleIds: ['owner'] }, 'ar', { home: 'x' });
    const so = nav.flatMap((s) => s.items).find((i) => i.id === 'sales_order');
    expect(so?.href).toBe('/records/sales_order/');
    expect(so?.label).toBe('أوامر البيع');
  });
});

describe('screenLinks (WEB-006, WEB-025)', () => {
  const links = (roles: string[]) =>
    screenLinks(fixtureHomes, fixtureDefinitions, { roleIds: roles }, { departments: 'Departments', reports: 'Reports' });
  const hrefs = (roles: string[]) => links(roles).map((i) => i.href);

  it('links the owner to the department homes and the reports', () => {
    expect(hrefs(['owner'])).toEqual(['/departments/sales/', '/reports/']);
  });
  it('denies by default and opens the first department the caller may see', () => {
    expect(hrefs([])).toEqual([]);
    expect(hrefs(['nobody'])).toEqual([]);
    expect(hrefs(['warehouse_keeper'])).toEqual(['/departments/purchasing/']); // no sales home, no reports
    expect(hrefs(['accountant'])).toEqual(['/departments/sales/', '/reports/']);
  });
  it('points at routes that exist', () => {
    const app = join(__dirname, '../app/(app)');
    expect(existsSync(join(app, 'reports/page.tsx'))).toBe(true);
    expect(existsSync(join(app, 'departments/[dept]/page.tsx'))).toBe(true);
  });
  it('marks the departments link current on every department page', () => {
    const [departments, reports] = links(['owner']);
    for (const d of fixtureHomes) expect(isCurrent(departments!, `/departments/${d.id}/`)).toBe(true);
    expect(isCurrent(departments!, '/reports/')).toBe(false);
    expect(isCurrent(reports!, '/reports/')).toBe(true);
  });
});

describe('session placeholder', () => {
  it('mirrors one tenant token and refuses a suspended workspace', async () => {
    if (fixtureSession.status !== 'ready') throw new Error('fixture');
    const ok = await placeholderSwitchWorkspace(fixtureSession.claims, 'tenant-fixture-b');
    expect(ok.ok && ok.claims.tenantId).toBe('tenant-fixture-b');
    expect(callerOf(fixtureSession.claims).roleIds).toEqual(['owner']);
    expect((await placeholderSwitchWorkspace(fixtureSession.claims, 'tenant-fixture-c')).ok).toBe(false);
    expect((await placeholderSwitchWorkspace(fixtureSession.claims, 'unknown')).ok).toBe(false);
  });
});
