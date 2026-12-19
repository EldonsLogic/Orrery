// @vitest-environment jsdom
// WEB-062: the approval page over the loopback demo host: read-only, and never a fixture when the host fails.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import ApprovalPage from '../app/(app)/approval/page';
import { fixtureReview } from './fixture';
import { fetchReview } from './live';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const live = { url: 'http://127.0.0.1:8766', token: 't'.repeat(32) };
const answer = (body: unknown, status = 200) => vi.fn(async () => new Response(JSON.stringify(body), { status }));

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

async function mount(locale: 'ar' | 'en' = 'en') {
  vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', live.url);
  vi.stubEnv('NEXT_PUBLIC_DEMO_TOKEN', live.token);
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        <ApprovalPage />
      </NextIntlClientProvider>,
    );
  });
  await act(() => new Promise((r) => setTimeout(r, 20)));
  return host.textContent ?? '';
}

describe('fetchReview', () => {
  it('reads the review with the demo token and turns every decision off', async () => {
    const fetch = answer({ status: 'review', view: fixtureReview });
    vi.stubGlobal('fetch', fetch);
    const state = await fetchReview(live);
    expect(fetch).toHaveBeenCalledWith(`${live.url}/v1/discovery/review`, expect.objectContaining({ headers: { authorization: `Bearer ${live.token}` }, redirect: 'error', credentials: 'omit' }));
    if (state.status !== 'review') throw new Error(state.status);
    expect(state.view.canDecide).toBe(false);
    expect(state.view.decisions.map((d) => d.allowed)).toEqual([false, false, false]);
  });

  it.each([
    ['a refusal', answer({ error: {} }, 401)],
    ['an unknown status', answer({ status: 'approved' })],
    ['a view without its parts', answer({ status: 'review', view: { sections: [] } })],
    ['an unknown section', answer({ status: 'review', view: { ...fixtureReview, sections: [{ id: 'other' }] } })],
    ['a network error', vi.fn(async () => Promise.reject(new Error('down')))],
  ])('is an error on %s', async (_, fetch) => {
    vi.stubGlobal('fetch', fetch);
    expect((await fetchReview(live)).status).toBe('error');
  });

  it('sends nothing without a token', async () => {
    const fetch = answer({});
    vi.stubGlobal('fetch', fetch);
    expect((await fetchReview({ url: live.url, token: '' })).status).toBe('error');
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe('approval page in live mode', () => {
  it.each(['en', 'ar'] as const)('shows the draft with a plain reason and disabled decisions (%s)', async (locale) => {
    vi.stubGlobal('fetch', answer({ status: 'review', view: fixtureReview }));
    const text = await mount(locale);
    const m = messages[locale].ownerApproval;
    expect(text).toContain(m.live.readOnly);
    expect(text).not.toContain(m.ui.sampleNotice);
    const buttons = [...host!.querySelectorAll('button')];
    expect(buttons).toHaveLength(3);
    expect(buttons.every((b) => b.disabled)).toBe(true);
  });

  it.each(['en', 'ar'] as const)('has words for the notes the demo host sends (%s)', async (locale) => {
    const sections = fixtureReview.sections.map((s) => (s.id === 'cost' ? { ...s, notes: ['oa.cost.not_production_eligible'] } : s));
    vi.stubGlobal('fetch', answer({ status: 'review', view: { ...fixtureReview, sections } }));
    const text = await mount(locale);
    expect(text).toContain(messages[locale].ownerApproval.cost.not_production_eligible);
    expect(text).not.toContain(messages[locale].ownerApproval.ui.unknownLabel);
  });

  it.each([
    ['incomplete', answer({ status: 'incomplete' })],
    ['error', answer({}, 500)],
  ] as const)('shows %s and no fixture data', async (state, fetch) => {
    vi.stubGlobal('fetch', fetch);
    const text = await mount();
    expect(text).toContain(messages.en.ownerApproval.live[state]);
    expect(text).not.toContain(messages.en.ownerApproval.section.cost);
    expect(host!.querySelectorAll('button')).toHaveLength(0);
  });

  it('shows the error for a view the screen cannot draw', async () => {
    vi.stubGlobal('fetch', answer({ status: 'review', view: { ...fixtureReview, sections: [{ id: 'cost' }] } }));
    vi.spyOn(console, 'error').mockImplementation(() => {});
    expect(await mount()).toContain(messages.en.ownerApproval.live.error);
    vi.restoreAllMocks();
  });
});
