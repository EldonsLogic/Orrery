// @vitest-environment jsdom
// WEB-062: the two lines round the bar of the plan page in the online demo: whose the bar is, and how far the practice company is.
// The page itself is drawn, so the tests also see that it passes the practice company's part on. The service is a fake.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../../i18n';
import { fixtureBlueprint } from '../../blueprint/fixture';
import type { LiveServices } from '../../lib/live';
import built from '../practice/fixture.json';
import { LiveBlueprint } from './LiveBlueprint';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const ONLINE: LiveServices = { url: '', token: '', online: true };
/** As the service sends it: practise() with the three keys it adds. */
const company = { ...built, held: built.held.map((h) => ({ ...h, against: null })), vatRegistered: true, approved: [] };
const CHECKS = company.build.checks;

let root: Root | null = null;
let host: HTMLElement;
let asked: string[];
function serve({ approved, practice = company, status = 200 }: { approved: boolean; practice?: object; status?: number }) {
  asked = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    asked.push(url);
    if (url.endsWith('/practice')) return new Response(JSON.stringify(practice), { status });
    if (url.endsWith('/next')) return new Response(JSON.stringify({ next: [] }));
    return new Response(JSON.stringify({ status: 'draft', blueprint: fixtureBlueprint, ...(approved ? { buildState: 'owner_approved' } : {}) }));
  }));
}
async function mount(locale: Locale, services = ONLINE) {
  host = document.body.appendChild(document.createElement('main'));
  root = createRoot(host);
  await act(async () => root!.render(
    <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
      <LiveBlueprint services={services} roles={['owner']} locale={locale} />
    </NextIntlClientProvider>,
  ));
  for (let n = 0; n < 3; n++) await act(async () => new Promise((r) => setTimeout(r, 0))); // the plan, then the practice company
}
/** What stands in the block of the bar, without the bar: its lines in their order. */
const lines = () => [...host.querySelectorAll('[class*="barOf"]')].map((p) => p.textContent!.trim());
const way = () => host.querySelector('[class*="barOf"] a');

beforeEach(() => vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined })));
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllGlobals();
});

describe.each(['en', 'ar'] as const)('the bar of the plan page in the online demo (%s)', (locale) => {
  const t = messages[locale].blueprint.bar;

  it('before the approval: whose the bar is, and what we do once the plan is approved', async () => {
    serve({ approved: false });
    await mount(locale);
    expect(lines()).toEqual([t.real, t.practiceLater]);
    expect(way()).toBeNull();
    expect(asked).not.toContain('/v1/demo/practice'); // there is none yet
  });

  it('after the approval: the practice company is built and tested, with the way to it', async () => {
    serve({ approved: true });
    await mount(locale);
    expect(lines()).toEqual([t.real, `${t.practice} ${t.open}`]);
    expect([way()!.textContent, way()!.getAttribute('href')]).toEqual([t.open, expect.stringMatching(/^\/practice\/?$/)]);
    expect((await axe.run(host, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa'] }, rules: { 'color-contrast': { enabled: false } } })).violations).toEqual([]);
  });

  it.each([
    ['a check failed', { practice: { ...company, build: { ...company.build, checks: { ...CHECKS, passed: CHECKS.total - 1 } } } }],
    ['the test month did not pass', { practice: { ...company, month: { ...company.month, verdict: 'fail' } } }],
    ['the service refuses the plan', { status: 422, practice: { ok: false, error: { code: 'PRACTICE-PLAN', message: { en: 'No', ar: 'لا' } } } }],
    ['the answer cannot be read', { practice: {} }],
  ])('says nothing of a practice company when %s', async (_, answer) => {
    serve({ approved: true, ...answer });
    await mount(locale);
    expect(asked).toContain('/v1/demo/practice');
    expect(lines()).toEqual([t.real]);
  });

  it('outside the online demo the bar stands alone, and no practice company is asked for', async () => {
    serve({ approved: true });
    await mount(locale, { url: 'http://127.0.0.1:8766', token: 't'.repeat(32) });
    expect(host.querySelector(`[aria-label="${messages[locale].marks.progress.title}"]`)).not.toBeNull();
    expect(lines()).toEqual([]);
    expect(asked).toEqual(['http://127.0.0.1:8766/v1/discovery/draft']);
  });
});

it('has its four texts in both languages, and in Arabic letters in the Arabic one', () => {
  const [en, ar] = [messages.en.blueprint.bar, messages.ar.blueprint.bar];
  expect(Object.keys(ar).sort()).toEqual(Object.keys(en).sort());
  for (const [key, said] of Object.entries(ar)) expect(said, key).toMatch(/^[\u0600-\u06ff\s:]+$/);
});
