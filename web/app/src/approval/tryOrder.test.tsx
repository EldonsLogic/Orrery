// @vitest-environment jsdom
// WEB-062: "Try your plan" on the approved plan. The host is a fake; no request leaves the test.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { LiveApproval } from './LiveApproval';
import { fixtureReview } from './fixture';
import { tryOrder } from './tryOrder';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const live = { url: '', token: '', online: true };
const manager = { en: 'General manager', ar: 'المدير العام' };
const owner = { en: 'Owner', ar: 'المالك' };
const waits = { ok: true, amount: '80,000', currency: 'AED', limit: '75,000', steps: [{ role: manager, hours: 48, then: owner }] };
const approvedView = { ...fixtureReview, canDecide: false, state: { value: 'approved', labelKey: 'oa.state.approved' },
  decisions: fixtureReview.decisions.map((d) => ({ ...d, allowed: false })), blockers: [{ key: 'already_decided', labelKey: 'oa.blocker.already_decided' }] };

let root: Root | null = null;
let host: HTMLElement;
const serve = (view: unknown, status: number, body: unknown) => {
  const f = vi.fn<typeof fetch>(async (url) => String(url).endsWith('/try')
    ? new Response(JSON.stringify(body), { status }) : new Response(JSON.stringify({ status: 'review', view })));
  vi.stubGlobal('fetch', f);
  return f;
};
async function mount(locale: 'ar' | 'en') {
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]}><LiveApproval services={live} /></NextIntlClientProvider>));
}
async function ask(value: string) {
  const field = host.querySelector<HTMLInputElement>('form input')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, value);
    field.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => host.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
}
const plain = () => host.textContent!.replace(/[\u2068\u2069]/g, '');
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllGlobals();
});

describe('Try your plan', () => {
  it('is not offered before the plan is approved', async () => {
    serve(fixtureReview, 200, waits);
    await mount('en');
    expect(plain()).not.toContain(messages.en.ownerApproval.try.title);
  });

  it.each(['en', 'ar'] as const)('shows who approves, when it passes on, and that nothing is built (%s)', async (locale) => {
    const f = serve(approvedView, 200, waits);
    await mount(locale);
    const m = messages[locale].ownerApproval;
    expect(plain()).toContain(m.state.approved);
    expect(plain()).toContain(m.try.notBuilt);
    expect(plain()).not.toContain(m.ui.blockers);
    await ask('80,000');
    const sent = f.mock.calls.at(-1)!;
    expect(sent[0]).toBe('/v1/discovery/try');
    expect(sent[1]).toMatchObject({ method: 'POST', credentials: 'same-origin', body: '{"amount":"80,000"}' });
    expect(plain()).toContain('AED 80,000');
    expect(plain()).toContain('AED 75,000');
    expect(plain()).toContain(manager[locale]);
    expect(plain()).toContain(owner[locale]);
    expect(plain()).toContain('48');
  });

  it.each(['en', 'ar'] as const)('comes first on the approved page, under a title that says it is approved (%s)', async (locale) => {
    serve(approvedView, 200, waits);
    await mount(locale);
    const m = messages[locale].ownerApproval;
    expect([...host.querySelectorAll('h1, h2')].slice(0, 3).map((h) => h.textContent)).toEqual([m.ui.approvedTitle, m.try.title, m.ui.glanceApproved]);
    expect(plain()).not.toContain(m.title);
  });

  it('says when an order needs no approval, and clears the answer when the amount changes', async () => {
    serve(approvedView, 200, { ...waits, amount: '10', steps: [] });
    await mount('en');
    await ask('10');
    expect(plain()).toContain('An order of AED 10 needs no approval.');
    const field = host.querySelector<HTMLInputElement>('form input')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, '99999');
      field.dispatchEvent(new Event('input', { bubbles: true }));
    });
    expect(plain()).not.toContain('needs no approval');
  });

  it.each([
    [400, { error: { code: 'amount' } }, 'amount'], [409, { error: { code: 'not_approved' } }, 'not_approved'],
    [500, { error: { code: '<b>' } }, 'generic'], [200, { ok: true }, 'generic'], [200, { ...waits, steps: [{}] }, 'generic'],
  ] as const)('a refusal or a broken answer is an error, never "no approval" (%s %#)', async (status, body, code) => {
    serve(approvedView, status, body);
    expect(await tryOrder(live, '5')).toBe(code);
    await mount('ar');
    await ask('5');
    expect(plain()).toContain(messages.ar.ownerApproval.try.error[code]);
  });
});
