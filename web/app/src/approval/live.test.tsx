// @vitest-environment jsdom
// WEB-062: the approval page over the loopback demo host: decisions as the host allows them, each with a one-time code
// from the owner's app (ADR-0133), and never a fixture when the host fails.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import ApprovalPage from '../app/(app)/approval/page';
import { SessionProvider } from '../components/shell/SessionProvider';
import { fixtureBlockedReview, fixtureReview } from './fixture';
import { fetchReview, livePort } from './live';
import type { DecisionRequest } from './types';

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
        <SessionProvider><ApprovalPage /></SessionProvider>
      </NextIntlClientProvider>,
    );
  });
  await act(() => new Promise((r) => setTimeout(r, 20)));
  return host.textContent ?? '';
}

describe('fetchReview', () => {
  it('reads the review with the demo token and keeps what the host allows', async () => {
    const fetch = answer({ status: 'review', view: fixtureReview });
    vi.stubGlobal('fetch', fetch);
    const state = await fetchReview(live);
    expect(fetch).toHaveBeenCalledWith(`${live.url}/v1/discovery/review`, expect.objectContaining({ headers: { authorization: `Bearer ${live.token}` }, redirect: 'error', credentials: 'omit' }));
    if (state.status !== 'review') throw new Error(state.status);
    expect(state.view.canDecide).toBe(fixtureReview.canDecide);
    expect(state.view.decisions.map((d) => d.allowed)).toEqual(fixtureReview.decisions.map((d) => d.allowed));
  });

  it.each([
    ['a refusal', answer({ error: {} }, 401)],
    ['an unknown status', answer({ status: 'approved' })],
    ['a view without its parts', answer({ status: 'review', view: { sections: [] } })],
    ['an unknown section', answer({ status: 'review', view: { ...fixtureReview, sections: [{ id: 'other' }] } })],
    ['sample parts that are no list', answer({ status: 'review', view: { ...fixtureReview, samples: 'compliance.zatca_sa' } })],
    ['a network error', vi.fn(async () => Promise.reject(new Error('down')))],
  ])('is an error on %s', async (_, fetch) => {
    vi.stubGlobal('fetch', fetch);
    expect((await fetchReview(live)).status).toBe('error');
  });

  it('says when the owner session on the host has ended', async () => {
    vi.stubGlobal('fetch', answer({ error: { code: 'session_expired' } }, 401));
    expect((await fetchReview(live)).status).toBe('expired');
  });

  it('sends nothing without a token', async () => {
    const fetch = answer({});
    vi.stubGlobal('fetch', fetch);
    expect((await fetchReview({ url: live.url, token: '' })).status).toBe('error');
    expect(fetch).not.toHaveBeenCalled();
  });
});

const req: DecisionRequest = {
  tenantId: fixtureReview.tenantId, blueprintId: fixtureReview.blueprintId, decision: 'approve', reason: 'agree', note: '',
  seenBlueprintDigest: fixtureReview.blueprintDigest, seenQuoteDigest: fixtureReview.quoteDigest, confirmations: ['gaps', 'quote', 'summary'],
};

describe('livePort', () => {
  it('sends the decision and the code in the body, never in the address', async () => {
    const fetch = answer({ ok: true, state: {} });
    vi.stubGlobal('fetch', fetch);
    expect(await livePort(live, () => ' 123456 ').decide(req)).toEqual({ ok: true });
    const [address, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(address).toBe(`${live.url}/v1/discovery/decision`);
    expect(init).toMatchObject({ method: 'POST', credentials: 'omit', redirect: 'error', headers: { authorization: `Bearer ${live.token}` } });
    expect(JSON.parse(init.body as string)).toEqual({ ...req, code: '123456' });
  });

  it('asks for the code when none was typed', async () => {
    const fetch = answer({ ok: true });
    vi.stubGlobal('fetch', fetch);
    expect(await livePort(live, () => '  ').decide(req)).toEqual({ ok: false, code: 'code_missing' });
    expect(fetch).not.toHaveBeenCalled();
  });

  // the same words as for no code at all: they say only that nothing was sent, which holds after a lost answer too
  it.each(['12345', 'abcdef', '123456789'])('sends nothing without a well-formed code (%j)', async (code) => {
    const fetch = answer({ ok: true });
    vi.stubGlobal('fetch', fetch);
    expect(await livePort(live, () => code).decide(req)).toEqual({ ok: false, code: 'code_missing' });
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([
    [answer({ error: { code: 'step_up_failed' } }, 403), 'step_up_failed'],
    [answer({ error: { code: 'step_up_locked' } }, 429), 'step_up_locked'],
    [answer({ error: { code: 'OA-006' } }, 409), 'OA-006'],
    [answer({ error: { code: 'session_expired' } }, 401), 'session_expired'],
    [answer({ error: { code: '<b>x</b>' } }, 409), 'generic'],
    [answer({ ok: 'yes' }), 'generic'],
    [vi.fn(async () => Promise.reject(new Error('down'))), 'generic'],
  ])('turns every refusal into a known code (%#)', async (fetch, code) => {
    vi.stubGlobal('fetch', fetch);
    expect(await livePort(live, () => '123456').decide(req)).toEqual({ ok: false, code });
  });

  it.each(['en', 'ar'] as const)('has words for the step-up refusals (%s)', (locale) => {
    const e = messages[locale].ownerApproval.error as Record<string, string>;
    expect(e.step_up_failed).toBeTruthy();
    expect(e.step_up_locked).toBeTruthy();
    expect(e.code_missing).toBeTruthy();
    expect(e.session_expired).toBeTruthy();
  });
});

describe('approval page in live mode', () => {
  const off = { ...fixtureReview, canDecide: false, decisions: fixtureReview.decisions.map((d) => ({ ...d, allowed: false })) };

  it.each(['en', 'ar'] as const)('asks for no code when the host allows no decision (%s)', async (locale) => {
    vi.stubGlobal('fetch', answer({ status: 'review', view: off }));
    const text = await mount(locale);
    const m = messages[locale].ownerApproval;
    expect(text).not.toContain(m.live.code);
    expect(text).not.toContain(m.ui.sampleNotice);
    expect(host!.querySelector('#oa-step-up-code')).toBeNull();
    const buttons = [...host!.querySelectorAll('button')];
    expect(buttons).toHaveLength(3);
    expect(buttons.every((b) => b.disabled)).toBe(true);
  });

  it.each(['en', 'ar'] as const)('asks for a one-time code when the host allows decisions (%s)', async (locale) => {
    vi.stubGlobal('fetch', answer({ status: 'review', view: fixtureReview }));
    await mount(locale);
    const m = messages[locale].ownerApproval;
    expect(host!.querySelector('#oa-step-up-code')).toBeNull(); // the code is short-lived: asked for beside the send button
    await act(async () => [...host!.querySelectorAll<HTMLButtonElement>('button')].find((b) => !b.disabled)!.click());
    expect(host!.textContent).toContain(m.live.code);
    const field = host!.querySelector<HTMLInputElement>('#oa-step-up-code');
    expect(field?.getAttribute('autocomplete')).toBe('one-time-code');
    expect(field!.compareDocumentPosition([...host!.querySelectorAll('button')].at(-1)!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it.each([
    ['en', fixtureReview], ['ar', fixtureReview], ['en', off], ['ar', off],
  ] as const)('always says the covered items are examples (%s)', async (locale, view) => {
    vi.stubGlobal('fetch', answer({ status: 'review', view }));
    const text = await mount(locale);
    expect(messages[locale].ownerApproval.live.examples).toBeTruthy();
    expect(text).toContain(messages[locale].ownerApproval.live.examples);
  });

  it.each(['en', 'ar'] as const)('asks for a missing code in words that fit any phone (%s)', async (locale) => {
    vi.stubGlobal('fetch', answer({ status: 'review', view: fixtureReview, notCovered: null }));
    await mount(locale);
    const m = messages[locale].ownerApproval;
    const press = (label: string) => act(async () => [...host!.querySelectorAll('button')].find((b) => b.textContent!.includes(label))!.click());
    await press(m.decision.approve);
    for (const c of host!.querySelectorAll<HTMLInputElement>('fieldset input')) await act(async () => c.click());
    await press(m.ui.submit.replace('{decision}', m.decision.approve));
    expect(host!.querySelector('[role="alert"]')!.textContent).toBe(m.error.code_missing);
    expect(m.error.code_missing).not.toMatch(/authenticator|المصادقة/);
  });

  const approvedView = { ...off, state: { value: 'approved', labelKey: 'oa.state.approved' }, buildStateKey: 'oa.build.owner_approved', blockers: [{ key: 'already_decided', labelKey: 'oa.blocker.already_decided' }] };
  const press = (label: string) => act(async () => [...host!.querySelectorAll('button')].find((b) => b.textContent!.includes(label))!.click());
  const settle = () => act(() => new Promise((r) => setTimeout(r, 20)));
  /** Types a code and presses Send on the open form. */
  async function sendCode(locale: 'ar' | 'en' = 'en') {
    const m = messages[locale].ownerApproval;
    const field = host!.querySelector<HTMLInputElement>('#oa-step-up-code')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, '123456');
      field.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await press(m.ui.submit.replace('{decision}', m.decision.approve));
    await settle();
  }
  async function openApprove(locale: 'ar' | 'en' = 'en') {
    await mount(locale);
    await press(messages[locale].ownerApproval.decision.approve);
    for (const c of host!.querySelectorAll<HTMLInputElement>('fieldset input')) await act(async () => c.click());
  }

  describe('a tab left open while the plan was decided elsewhere', () => {
    async function send(code: string, later: () => Response) {
      let reads = 0;
      vi.stubGlobal('fetch', vi.fn(async (url: string) => (url.endsWith('/decision') ? new Response(JSON.stringify({ error: { code } }), { status: 409 })
        : reads++ === 0 ? new Response(JSON.stringify({ status: 'review', view: fixtureReview })) : later())));
      await openApprove();
      await sendCode();
      return { m: messages.en.ownerApproval, reads: () => reads };
    }
    it('shows the approved plan instead of asking again', async () => {
      const { m } = await send('OA-005', () => new Response(JSON.stringify({ status: 'review', view: approvedView })));
      expect(host!.querySelector('h1')!.textContent).toBe(m.ui.approvedTitle);
      expect(host!.textContent).not.toContain(m.error['OA-005']);
      expect(host!.textContent).toContain(m.try.title);
      expect(document.activeElement).toBe(host!.querySelector('h1'));
    });
    it.each([
      ['the host does not answer', () => new Response('', { status: 500 })],
      ['the plan is another one now', () => new Response(JSON.stringify({ status: 'review', view: { ...fixtureReview, blueprintDigest: 'e'.repeat(64) } }))],
    ])('keeps the page and the reason when %s', async (_, later) => {
      const { m } = await send('OA-005', later);
      expect(host!.textContent).toContain(m.error['OA-005']);
      expect(host!.querySelector('fieldset')).not.toBeNull();
    });
    it.each(['step_up_failed', 'step_up_locked', 'OA-006'])('reads nothing again for a refusal that says it all (%s)', async (code) => {
      const { reads } = await send(code, () => new Response('', { status: 500 }));
      expect(reads()).toBe(1);
    });
  });

  describe('an answer that comes late or not at all', () => {
    const says = (view: unknown) => new Response(JSON.stringify({ status: 'review', view }));
    /** Decisions are answered from `decisions`, reads of the plan from `reads`, one after the other. */
    const service = (decisions: (() => Response)[], reads: (() => Response | Promise<Response>)[]) =>
      vi.stubGlobal('fetch', vi.fn(async (url: string) => (url.endsWith('/decision') ? decisions : reads).shift()!()));
    const refused = () => new Response(JSON.stringify({ error: { code: 'OA-005' } }), { status: 409 });

    it.each([
      ['the owner has approved', () => new Response(JSON.stringify({ ok: true }))],
      ['another owner has approved', refused],
    ])('an old answer does not put "waiting" back after %s', async (_, second) => {
      let late: (r: Response) => void = () => {};
      service([refused, second], [() => says(fixtureReview), () => new Promise((r) => { late = r; }), () => says(approvedView)]);
      await openApprove();
      await sendCode();
      await sendCode();
      const m = messages.en.ownerApproval;
      expect(host!.querySelector('h1')!.textContent).toBe(m.ui.approvedTitle);
      late(says(fixtureReview)); // read before the approval, and slow
      await settle();
      expect(host!.querySelector('h1')!.textContent).toBe(m.ui.approvedTitle);
      expect(host!.textContent).not.toContain(m.state.awaiting);
    });

    it.each(['en', 'ar'] as const)('a lost answer is not called "nothing was recorded" (%s)', async (locale) => {
      const lost = () => { throw new TypeError('connection lost'); };
      service([lost], [() => says(fixtureReview), lost]);
      await openApprove(locale);
      await sendCode(locale);
      const said = host!.querySelector('#oa-refused')!.textContent;
      expect(said).toBe(messages[locale].ownerApproval.error.generic);
      expect(said).not.toMatch(/nothing was recorded|لم يُسجَّل/i);
      expect(said).toContain(locale === 'ar' ? 'أعد تحميل هذه الصفحة' : 'Reload this page');
    });
  });

  describe('a refused Reject or Ask for changes, when the plan turns out to be decided otherwise', () => {
    const says = (view: unknown) => new Response(JSON.stringify({ status: 'review', view }));
    const refusal = (code: string) => new Response(JSON.stringify({ error: { code } }), { status: 409 });
    const decided = (value: 'rejected' | 'changes_requested') => ({ ...off, state: { value, labelKey: `oa.state.${value}` }, blockers: approvedView.blockers });
    /** Opens the form of a decision, picks its first reason and presses Send with a code. */
    async function decide(decision: 'reject' | 'request_changes', locale: 'ar' | 'en' = 'en') {
      const m = messages[locale].ownerApproval;
      await press(m.decision[decision]);
      const reason = host!.querySelector('select');
      if (reason) await act(async () => {
        reason.value = reason.options[1]!.value;
        reason.dispatchEvent(new Event('change', { bubbles: true }));
      });
      const field = host!.querySelector<HTMLInputElement>('#oa-step-up-code')!;
      await act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, '123456');
        field.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await press(m.ui.submit.replace('{decision}', m.decision[decision]));
      await settle();
    }
    /** The first read is the open plan, the one after the refusal is `later`. */
    async function refused(decision: 'reject' | 'request_changes', later: () => Response | Promise<Response>, locale: 'ar' | 'en' = 'en') {
      let reads = 0;
      vi.stubGlobal('fetch', vi.fn(async (url: string) => (url.endsWith('/decision') ? refusal('OA-007') : reads++ === 0 ? says(fixtureReview) : later())));
      await mount(locale);
      await decide(decision, locale);
    }

    it.each([
      ['en', 'reject', approvedView], ['ar', 'reject', approvedView], ['en', 'request_changes', approvedView], ['ar', 'request_changes', approvedView],
      ['en', 'request_changes', decided('rejected')], ['en', 'reject', decided('changes_requested')],
    ] as const)('keeps the refusal on the page (%s, %s)', async (locale, decision, view) => {
      await refused(decision, () => says(view), locale);
      const said = host!.querySelectorAll('#oa-refused');
      expect(said).toHaveLength(1);
      expect(said[0]!.textContent).toBe(messages[locale].ownerApproval.error['OA-007']);
      expect(document.activeElement).toBe(said[0]);
      expect(host!.querySelector('fieldset, #oa-step-up-code')).toBeNull();
    });

    it.each([['reject', 'rejected'], ['request_changes', 'changes_requested']] as const)('says nothing where the plan shows what was sent (%s)', async (decision, state) => {
      await refused(decision, () => says(decided(state)));
      expect(host!.querySelector('h1')!.textContent).toBe(messages.en.ownerApproval.after[state]);
      expect(host!.textContent).not.toContain(messages.en.ownerApproval.error['OA-007']);
    });

    it('goes by what was sent, also when another button was pressed before the plan was read again', async () => {
      let late: (r: Response) => void = () => {};
      await refused('reject', () => new Promise((r) => { late = r; }));
      await press(messages.en.ownerApproval.decision.approve);
      late(says(approvedView));
      await settle();
      expect(host!.querySelector('#oa-refused')!.textContent).toBe(messages.en.ownerApproval.error['OA-007']);
    });

    it('drops a word about the code once there is nothing left to send', async () => {
      let late: (r: Response) => void = () => {};
      await refused('reject', () => new Promise((r) => { late = r; }));
      const m = messages.en.ownerApproval;
      await press(m.ui.submit.replace('{decision}', m.decision.reject)); // the field is empty now
      expect(host!.querySelector('#oa-refused')!.textContent).toBe(m.error.code_missing);
      late(says(approvedView));
      await settle();
      expect(host!.querySelector('h1')!.textContent).toBe(m.ui.approvedTitle);
      expect(host!.textContent).not.toContain(m.error.code_missing);
    });
  });

  it('empties the code field once it has been answered', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url.endsWith('/decision')
      ? new Response(JSON.stringify({ error: { code: 'step_up_failed' } }), { status: 403 })
      : new Response(JSON.stringify({ status: 'review', view: fixtureReview })))));
    await openApprove();
    await sendCode();
    expect(host!.querySelector('#oa-refused')!.textContent).toBe(messages.en.ownerApproval.error.step_up_failed);
    expect(host!.querySelector<HTMLInputElement>('#oa-step-up-code')!.value).toBe('');
  });

  describe('the parts of the online demo', () => {
    /** The plan from the local host or the online demo, which also has a test phone and a next step. */
    async function show(view: unknown, online: boolean, locale: 'ar' | 'en' = 'en') {
      vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', online ? '1' : '');
      const fetch = vi.fn(async (url: string) => new Response(JSON.stringify(
        url.endsWith('/demo/next') ? { next: ['practice'] } : url.endsWith('/demo/phone') ? { code: '123456', seconds: 30 } : { status: 'review', view },
      )));
      vi.stubGlobal('fetch', fetch);
      await mount(locale);
      return () => fetch.mock.calls.map(([url]) => url).filter((url) => url.includes('/v1/demo/'));
    }
    it.each([true, false])('shows the test phone with the code field only in the online demo (online: %s)', async (online) => {
      const asked = await show(fixtureReview, online);
      await press(messages.en.ownerApproval.decision.approve);
      await settle();
      expect(host!.querySelector('#oa-step-up-code')).not.toBeNull();
      expect(host!.querySelector('#test-phone-title') !== null).toBe(online);
      expect(asked()).toEqual(online ? ['/v1/demo/phone'] : []);
    });
    it.each([['en', true], ['ar', true], ['en', false]] as const)('says at once what a judge can do with a plan that cannot go live yet, in the online demo only (%s, online: %s)', async (locale, online) => {
      const m = messages[locale];
      const sections = fixtureReview.sections.map((x) => (x.id === 'gaps' ? { ...x, blocksProductionKey: 'oa.gaps.blocks_production' } : x));
      await show({ ...fixtureReview, sections }, online, locale);
      const glance = host!.querySelector('section[aria-labelledby="oa-glance"]')!.textContent!;
      const gaps = host!.querySelector('section[aria-labelledby="oa-gaps"] [role="note"]')!.textContent!;
      expect(glance.includes(m.ownerApproval.gaps.blocks_production_short + m.demo.draft)).toBe(online); // nothing between them
      expect(gaps).toBe(m.ownerApproval.gaps.blocks_production + (online ? m.demo.draft : ''));
      expect(glance).toContain(m.ownerApproval.gaps.blocks_production_short);
    });
    it.each([
      ['of a plan that waits', fixtureReview, true],
      ['of an approved plan that a second owner may still decide on', { ...fixtureReview, state: approvedView.state }, false],
      ['to a person who may not decide', off, false],
      ['when only the approval is off', fixtureBlockedReview, false],
    ] as const)('that sentence stands there only for who can approve now: %s', async (_, view, said) => {
      const sections = view.sections.map((x) => (x.id === 'gaps' ? { ...x, blocksProductionKey: 'oa.gaps.blocks_production' } : x));
      await show({ ...view, sections }, true);
      expect(host!.querySelector('section[aria-labelledby="oa-gaps"] [role="note"]')!.textContent).toContain(messages.en.ownerApproval.gaps.blocks_production.split(':')[0]); // the sentence beside it stands there
      expect(host!.textContent!.includes(messages.en.demo.draft)).toBe(said);
    });
    it('no longer says it once the plan changed or the decision is sent', async () => {
      const sections = fixtureReview.sections.map((x) => (x.id === 'gaps' ? { ...x, blocksProductionKey: 'oa.gaps.blocks_production' } : x));
      const view = { ...fixtureReview, sections };
      for (const reply of [() => new Response('{"error":{"code":"OA-006"}}', { status: 409 }), () => new Response(JSON.stringify({ ok: true }))]) {
        vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
        vi.stubGlobal('fetch', vi.fn(async (url: string) => (url.endsWith('/decision') ? reply() : new Response(JSON.stringify({ status: 'review', view })))));
        await openApprove();
        expect(host!.textContent).toContain(messages.en.demo.draft);
        await sendCode();
        expect(host!.textContent).not.toContain(messages.en.demo.draft);
      }
    });
    it.each([true, false])('shows the way on from an approved plan only in the online demo (online: %s)', async (online) => {
      const asked = await show(approvedView, online);
      expect(host!.querySelector('h1')!.textContent).toBe(messages.en.ownerApproval.ui.approvedTitle);
      expect(host!.querySelector('a[href="/practice/"], a[href="/practice"]') !== null).toBe(online);
      expect(asked()).toEqual(online ? ['/v1/demo/next'] : []);
    });
  });

  it.each(['en', 'ar'] as const)('opens on the title, with no notice above it (%s)', async (locale) => {
    const sections = fixtureReview.sections.map((s) => (s.id === 'gaps' ? { ...s, blocksProductionKey: 'oa.gaps.blocks_production' } : s));
    vi.stubGlobal('fetch', answer({ status: 'review', view: { ...fixtureReview, sections } }));
    const text = await mount(locale);
    expect(text.startsWith(messages[locale].ownerApproval.title)).toBe(true);
  });

  it.each(['en', 'ar'] as const)('shows that the plan cannot go live yet (%s)', async (locale) => {
    const sections = fixtureReview.sections.map((s) => (s.id === 'gaps' ? { ...s, blocksProductionKey: 'oa.gaps.blocks_production' } : s));
    vi.stubGlobal('fetch', answer({ status: 'review', view: { ...fixtureReview, sections } }));
    expect(await mount(locale)).toContain(messages[locale].ownerApproval.gaps.blocks_production);
  });

  it.each(['en', 'ar'] as const)('has words for the notes the demo host sends (%s)', async (locale) => {
    const sections = fixtureReview.sections.map((s) => (s.id === 'cost' ? { ...s, notes: ['oa.cost.not_production_eligible'] } : s));
    vi.stubGlobal('fetch', answer({ status: 'review', view: { ...fixtureReview, sections } }));
    const text = await mount(locale);
    expect(text).toContain(messages[locale].ownerApproval.cost.not_production_eligible);
    expect(text).not.toContain(messages[locale].ownerApproval.ui.unknownLabel);
  });

  it.each([
    ['en', 'AED 2,000 a month, planned, before VAT. This is not a final offer.'], ['ar', '\u2066AED\u00a02,000\u2069 شهريًا قبل الضريبة (سعر مخطط له). هذا ليس عرضًا نهائيًا.'],
  ] as const)('shows the planned price before VAT, that it is no final offer, and no other amount (%s)', async (locale, price) => {
    const sections = fixtureReview.sections.map((s) => (s.id === 'cost' ? { id: 'cost', labelKey: s.labelKey, plannedKey: 'oa.cost.planned' } : s));
    vi.stubGlobal('fetch', answer({ status: 'review', view: { ...fixtureReview, sections } }));
    await mount(locale);
    const section = host!.querySelector('section[aria-labelledby="oa-cost"]')!;
    // The sample company is Saudi: beside the price it says why that price is in dirhams.
    expect(section.textContent).toBe(messages[locale].ownerApproval.section.cost + price + messages[locale].ownerApproval.ui.priceInDirhams);
  });

  it.each(['en', 'ar'] as const)('says an open part in plain words and still shows one it has no words for (%s)', async (locale) => {
    const item = (ref: string) => ({ kindKey: 'oa.gap.kind.platform', status: 'uncovered', statusKey: 'oa.gap.status.uncovered', ref });
    const sections = fixtureReview.sections.map((s) => (s.id === 'gaps' ? { ...s, items: [item('platform.roles'), item('platform.other'), item('platform')], noneKey: null } : s));
    vi.stubGlobal('fetch', answer({ status: 'review', view: { ...fixtureReview, sections } }));
    const text = await mount(locale);
    const g = messages[locale].ownerApproval.gap;
    expect(text).toContain(g.item.platform.roles);
    expect(text).not.toContain('platform.');
    const rows = [...host!.querySelectorAll('section[aria-labelledby="oa-gaps"] li')].map((x) => x.textContent);
    expect(rows.slice(1)).toEqual([`${g.status.uncovered} ${g.kind.platform}`, `${g.status.uncovered} ${g.kind.platform}`]);
  });

  describe.each(['en', 'ar'] as const)('a legal part that is open (%s)', (locale) => {
    const g = messages[locale].ownerApproval.gap;
    const line = async (ref: string, status: 'partial' | 'uncovered') => {
      const items = [{ kindKey: 'oa.gap.kind.compliance', status, statusKey: `oa.gap.status.${status}`, ref }];
      const sections = fixtureReview.sections.map((s) => (s.id === 'gaps' ? { ...s, items } : s));
      vi.stubGlobal('fetch', answer({ status: 'review', view: { ...fixtureReview, sections } }));
      await mount(locale);
      return host!.querySelector('section[aria-labelledby="oa-gaps"] li')!.textContent!.replace(/[\u2068\u2069]/g, '');
    };
    it('is said to be there in part when it is partly covered', async () => {
      expect(await line('einvoicing.uae_e_invoicing', 'partial')).toBe(`${g.status.partial} ${g.partly.replace('{name}', g.short.einvoicing.uae_e_invoicing)}`);
    });
    it.each(['uae_e_invoicing', 'zatca_phase1', 'zatca_phase2'] as const)('is said in words when it is not covered (%s)', async (mode) => {
      expect(await line(`einvoicing.${mode}`, 'uncovered')).toBe(`${g.status.uncovered} ${g.item.einvoicing[mode]}`);
    });
  });

  it.each([
    ['incomplete', answer({ status: 'incomplete' })],
    ['expired', answer({ error: { code: 'session_expired' } }, 401)],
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

describe('a decision the service answers with its own words (F1)', () => {
  const said = { en: 'Nothing was approved. Your plan is missing an answer.', ar: 'لم يُعتمد شيء. تنقص خطتك إجابة.' };
  const notReady = { code: 'plan_not_ready', question: 'q_vat_number', message: said };

  it.each(['plan_not_ready', 'no_effect'])('keeps the code and the words of %s', async (code) => {
    vi.stubGlobal('fetch', answer({ error: { ...notReady, code } }, 409));
    expect(await livePort(live, () => '123456').decide(req)).toEqual({ ok: false, code, message: said, question: 'q_vat_number' });
  });

  it('takes no words that are not in both languages', async () => {
    vi.stubGlobal('fetch', answer({ error: { code: 'no_effect', message: { en: 'only one' } } }, 409));
    expect(await livePort(live, () => '123456').decide(req)).toEqual({ ok: false, code: 'no_effect' });
  });

  it.each(['en', 'ar'] as const)('shows them, with a way to the chat (%s)', async (locale) => {
    const m = messages[locale].ownerApproval;
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url.endsWith('/decision')
      ? new Response(JSON.stringify({ error: notReady }), { status: 409 })
      : new Response(JSON.stringify({ status: 'review', view: fixtureReview })))));
    await mount(locale);
    const press = (label: string) => act(async () => [...host!.querySelectorAll('button')].find((b) => b.textContent!.includes(label))!.click());
    await press(m.decision.approve);
    for (const c of host!.querySelectorAll<HTMLInputElement>('fieldset input')) await act(async () => c.click());
    const field = host!.querySelector<HTMLInputElement>('#oa-step-up-code')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, '123456');
      field.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await press(m.ui.submit.replace('{decision}', m.decision.approve));
    await act(() => new Promise((r) => setTimeout(r, 20)));
    const refused = host!.querySelector('#oa-refused')!;
    expect(refused.textContent).toContain(said[locale]);
    expect(refused.querySelector('a')!.getAttribute('href')).toMatch(/^\/chat\/?$/);
    expect(refused.querySelector('a')!.textContent).toBe(m.live.toChat);
  });

  it.each(['en', 'ar'] as const)('says of an answer with no words that the decision cannot be confirmed (%s)', (locale) => {
    expect(messages[locale].ownerApproval.error['OA-015']).toBe(locale === 'en'
      ? "We can't confirm your decision. Open the plan again to see where it stands."
      : 'لا يمكننا تأكيد قرارك. افتح الخطة من جديد لترى وضعها الآن.');
  });

  it.each(['en', 'ar'] as const)('says an unchecked part in its own sentence, as an uncovered one (%s)', async (locale) => {
    const items = [{ kindKey: 'oa.gap.kind.compliance', status: 'not_analysed', statusKey: 'oa.gap.status.not_analysed', ref: 'vat.sa' }];
    const sections = fixtureReview.sections.map((s) => (s.id === 'gaps' ? { ...s, items } : s));
    vi.stubGlobal('fetch', answer({ status: 'review', view: { ...fixtureReview, sections } }));
    const text = await mount(locale);
    expect(text).toContain(messages[locale].ownerApproval.gap.item.vat.sa);
  });
});
